from terrafound.commit import _short_error

FOR_EACH = """
Error: Invalid for_each argument

  on modules/ecr-repos/main.tf line 49, in resource "aws_ecr_lifecycle_policy" "main":
  49:   for_each = length(local.lifecycle_rules) > 0 ? aws_ecr_repository.main : {}
"""


def test_config_error_points_at_default_mode():
    msg = _short_error(FOR_EACH)
    assert msg.startswith("Invalid for_each argument at modules/ecr-repos/main.tf:49")
    assert "without --import-only" in msg


def test_other_errors_are_kept_short():
    assert _short_error("Error: Cannot import non-existent remote object\n\nWhile attempting...") == \
        "Cannot import non-existent remote object"


def fake_tf(tmp_path, fails):
    from terrafound.tf import Diagnostic, Terraform, TerraformError

    tf = Terraform(root=tmp_path, workdir=tmp_path / "out", binary="python3")
    tf.plans = 0

    def plan(planfile, targets=None, refresh=True):
        tf.plans += 1
        if fails(set(targets or [])):
            raise TerraformError("plan failed", [Diagnostic("error", "AccessDenied", "403", None, None, None)])
        tf.last = set(targets or [])
        return []

    tf.plan = plan
    tf.plan_state = lambda planfile: {"targets": tf.last}
    tf.merge_instances = lambda src, addresses: src["targets"] & addresses
    return tf


PAIRS = {f"aws_sqs_queue.q{i}": f"id{i}" for i in range(8)}


def test_unattributed_error_is_narrowed_to_the_failing_import(tmp_path):
    from terrafound.commit import commit

    tf = fake_tf(tmp_path, lambda t: "aws_sqs_queue.q5" in t)
    res = commit(tf, PAIRS)
    assert set(res.failed) == {"aws_sqs_queue.q5"}
    assert set(res.imported) == set(PAIRS) - {"aws_sqs_queue.q5"}
    assert not res.via_cli


def test_error_that_hits_everything_fails_all_after_three_plans(tmp_path):
    from terrafound.commit import commit

    tf = fake_tf(tmp_path, lambda t: True)
    res = commit(tf, PAIRS)
    assert set(res.failed) == set(PAIRS) and not res.imported
    assert tf.plans == 3


def test_duplicate_azure_ids_never_reach_import_plan(tmp_path):
    from terrafound.commit import commit

    tf = fake_tf(tmp_path, lambda _: False)
    rid = "/subscriptions/sub-a/resourceGroups/rg"
    result = commit(tf, {"azurerm_resource_group.a": rid, "azurerm_resource_group.b": rid})
    assert set(result.failed) == {"azurerm_resource_group.a", "azurerm_resource_group.b"}
    assert not result.imported
    assert tf.plans == 0


def test_azure_id_in_resumed_state_is_not_imported_again(tmp_path):
    from terrafound.commit import commit

    tf = fake_tf(tmp_path, lambda _: False)
    rid = "/subscriptions/sub-a/resourceGroups/rg"
    tf.write_state({"resources": [{"mode": "managed", "type": "azurerm_resource_group", "name": "a",
                                  "instances": [{"attributes": {"id": rid}}]}]})
    result = commit(tf, {"azurerm_resource_group.b": rid})
    assert "azurerm_resource_group.b" in result.failed
    assert tf.plans == 0
