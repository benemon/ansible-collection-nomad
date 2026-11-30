import itertools
from unittest import mock

import pytest
from nomadpy import Deployment, Evaluation, Job, JobDiff, JobPlanResponse, JobRegisterResponse, JobSubmission, QueryMeta, UnexpectedResponseError, WriteMeta

import json

from ansible_collections.benemon.nomad.plugins.modules import nomad_job, nomad_job_info

from .conftest import Fail

SPEC = {"ID": "web", "Name": "web", "Type": "service", "TaskGroups": [{"Name": "g", "Count": 1}]}
RUNNING = Job(id="web", name="web", type="service", status="running")


def client(existing=None, diff_type="Added", evaluation=None, deployments=None):
    """client registers at job_modify_index 11; evaluations and deployments are served by ID, and each deployment ID
    maps to the statuses it reports in turn, the last repeating."""
    c = mock.MagicMock()
    if existing is None:
        c.jobs.info.side_effect = [UnexpectedResponseError(404), (RUNNING, QueryMeta())]
    else:
        c.jobs.info.return_value = (existing, QueryMeta())
    c.jobs.plan.return_value = (JobPlanResponse(diff=JobDiff(type=diff_type)), WriteMeta())
    c.jobs.register.return_value = (JobRegisterResponse(eval_id="ev1", job_modify_index=11), WriteMeta())
    evaluations = {"ev1": evaluation or Evaluation(id="ev1", status="complete", deployment_id="dep1"), "ev2": Evaluation(id="ev2", status="complete")}
    c.evaluations.info.side_effect = lambda eval_id, q=None: (evaluations[eval_id], QueryMeta(last_index=1))
    deployments = {"dep1": [deployment("dep1", "successful")], "dep0": [deployment("dep0", "failed", spec_index=5)], **(deployments or {})}
    c.deployments.info.side_effect = lambda dep_id, q=None: (
        deployments[dep_id].pop(0) if len(deployments[dep_id]) > 1 else deployments[dep_id][0], QueryMeta(last_index=2))
    c.jobs.latest_deployment.return_value = (deployments["dep0"][0], QueryMeta())
    return c


def deployment(dep_id, status, spec_index=11):
    return Deployment(id=dep_id, status=status, status_description="%s status" % status, job_spec_modify_index=spec_index, job_modify_index=spec_index + 1)


PLACEMENT_FAILED = dict(status="complete", failed_tg_allocs={"g": {"NodesExhausted": 1}}, blocked_eval="ev2")


def test_register_and_wait(run):
    c = client()
    result = run(nomad_job, dict(jobspec=SPEC), c)
    assert result["changed"] is True and result["eval_id"] == "ev1" and result["deployment"]["ID"] == "dep1"
    assert result["deployment"]["Status"] == "successful"
    assert result["job"]["Status"] == "running"
    c.jobs.register.assert_called_once_with(SPEC, policy_override=False, submission=None)


def test_hcl_is_parsed_by_the_server(run):
    c = client()
    c.jobs.parse_hcl.return_value = Job(id="web", type="service")
    run(nomad_job, dict(jobspec='job "web" {}'), c)
    c.jobs.parse_hcl.assert_called_once_with('job "web" {}', variables="")
    assert c.jobs.register.call_args.kwargs["submission"] == JobSubmission(source='job "web" {}', format="hcl2", variables="")
    assert c.jobs.register.call_args.args[0]["ID"] == "web"


def test_hcl_variables_reach_the_parser(run):
    c = client()
    c.jobs.parse_hcl.return_value = Job(id="web", type="service")
    run(nomad_job, dict(jobspec='job "web" {}', hcl_variables=dict(count=3, image="nginx:1.27", debug=False, tags=["a", "b"])), c)
    assert c.jobs.parse_hcl.call_args.kwargs["variables"] == 'count = 3\nimage = "nginx:1.27"\ndebug = false\ntags = ["a", "b"]'
    assert c.jobs.register.call_args.kwargs["submission"].variables == c.jobs.parse_hcl.call_args.kwargs["variables"]
    c = client()
    c.jobs.parse_hcl.return_value = Job(id="web", type="service")
    run(nomad_job, dict(jobspec='job "web" {}', hcl_variables=dict(cmd='echo ${HOME} %{x} $${y}', args=["${a}"])), c)
    assert c.jobs.parse_hcl.call_args.kwargs["variables"] == 'cmd = "echo $${HOME} %%{x} $$${y}"\nargs = ["$${a}"]'
    with pytest.raises(Fail, match="jobspec is a document, not HCL"):
        run(nomad_job, dict(jobspec=SPEC, hcl_variables=dict(count=3)), client())
    with pytest.raises(Fail, match="must be a string, number, boolean or a list"):
        run(nomad_job, dict(jobspec='job "web" {}', hcl_variables=dict(meta=dict(a=1))), c)


def test_namespace_in_the_specification_is_used_for_reads(run):
    c = client()
    run(nomad_job, dict(jobspec=dict(SPEC, Namespace="web", Region="eu")), c)
    c.set_namespace.assert_called_once_with("web")
    c.set_region.assert_called_once_with("eu")
    c = client(RUNNING, diff_type="None")
    run(nomad_job, dict(jobspec=SPEC), c)
    c.set_namespace.assert_not_called()


def test_json_text_is_the_document(run):
    c = client()
    run(nomad_job, dict(jobspec=json.dumps(SPEC)), c)
    c.jobs.parse_hcl.assert_not_called()
    assert c.jobs.register.call_args.args[0] == SPEC


def test_no_diff_is_unchanged(run):
    c = client(RUNNING, diff_type="None")
    assert run(nomad_job, dict(jobspec=SPEC), c)["changed"] is False
    c.jobs.register.assert_not_called()


def test_check_mode_plans_only(run):
    c = client(RUNNING, diff_type="Edited")
    result = run(nomad_job, dict(jobspec=SPEC), c, check_mode=True)
    assert result["changed"] is True and result["diff"]["after"] == SPEC
    c.jobs.register.assert_not_called()


def test_placement_failure_without_a_deployment_fails_at_once(run):
    c = client(evaluation=Evaluation(id="ev1", **PLACEMENT_FAILED))
    with pytest.raises(Fail) as e:
        run(nomad_job, dict(jobspec=SPEC), c)
    assert "could not place" in e.value.args[0]["msg"]
    assert e.value.args[0]["failed_tg_allocs"] == {"g": {"NodesExhausted": 1}} and e.value.args[0]["blocked_eval"] == "ev2"
    c.deployments.info.assert_not_called()


def test_placement_failure_with_a_collected_deployment_fails_at_once(run):
    c = client(evaluation=Evaluation(id="ev1", deployment_id="gone", **PLACEMENT_FAILED))
    c.deployments.info.side_effect = UnexpectedResponseError(404)
    with pytest.raises(Fail) as e:
        run(nomad_job, dict(jobspec=SPEC), c)
    assert "could not place" in e.value.args[0]["msg"] and "deployment" not in e.value.args[0]


def test_deregistration_with_unplaced_allocations_fails(run):
    c = client(RUNNING)
    c.jobs.deregister.return_value = ("ev3", WriteMeta())
    c.evaluations.info.side_effect = lambda eval_id, q=None: (Evaluation(id="ev3", **PLACEMENT_FAILED), QueryMeta(last_index=1))
    with pytest.raises(Fail) as e:
        run(nomad_job, dict(name="web", state="absent"), c)
    assert "could not place" in e.value.args[0]["msg"] and e.value.args[0]["failed_tg_allocs"] == {"g": {"NodesExhausted": 1}}


def test_placement_failure_with_a_deployment_for_another_version_fails_at_once(run):
    c = client(evaluation=Evaluation(id="ev1", deployment_id="dep9", **PLACEMENT_FAILED),
               deployments=dict(dep9=[deployment("dep9", "successful", spec_index=5)]))
    with pytest.raises(Fail) as e:
        run(nomad_job, dict(jobspec=SPEC), c)
    assert "could not place" in e.value.args[0]["msg"] and "deployment" not in e.value.args[0]


def test_placement_failure_then_successful_deployment_succeeds(run):
    c = client(evaluation=Evaluation(id="ev1", deployment_id="dep2", **PLACEMENT_FAILED),
               deployments=dict(dep2=[deployment("dep2", "running"), deployment("dep2", "successful")]))
    result = run(nomad_job, dict(jobspec=SPEC), c)
    assert result["deployment"]["ID"] == "dep2" and result["deployment"]["Status"] == "successful"
    assert "failed_tg_allocs" not in result


def test_placement_failure_then_failed_deployment_fails(run):
    c = client(evaluation=Evaluation(id="ev1", deployment_id="dep2", **PLACEMENT_FAILED),
               deployments=dict(dep2=[deployment("dep2", "running"), deployment("dep2", "failed")]))
    with pytest.raises(Fail) as e:
        run(nomad_job, dict(jobspec=SPEC), c)
    assert e.value.args[0]["msg"] == "deployment dep2 failed: failed status"
    assert e.value.args[0]["failed_tg_allocs"] == {"g": {"NodesExhausted": 1}}


def test_timeout_with_placement_failure_leads_with_it(run):
    c = client(evaluation=Evaluation(id="ev1", deployment_id="dep2", **PLACEMENT_FAILED), deployments=dict(dep2=[deployment("dep2", "running")]))
    with mock.patch.object(nomad_job, "time", mock.Mock(monotonic=mock.Mock(side_effect=itertools.count(0, 100)))), pytest.raises(Fail) as e:
        run(nomad_job, dict(jobspec=SPEC), c)
    assert e.value.args[0]["msg"].startswith("evaluation ev1 could not place every allocation; deployment dep2 did not finish within 300 seconds")
    assert e.value.args[0]["failed_tg_allocs"] == {"g": {"NodesExhausted": 1}} and e.value.args[0]["blocked_eval"] == "ev2"


def test_initializing_deployment_is_waited_for(run):
    c = client(deployments=dict(dep1=[deployment("dep1", "initializing"), deployment("dep1", "successful")]))
    assert run(nomad_job, dict(jobspec=SPEC), c)["deployment"]["Status"] == "successful"


def test_failed_deployment_fails(run):
    c = client(deployments=dict(dep1=[deployment("dep1", "failed")]))
    with pytest.raises(Fail) as e:
        run(nomad_job, dict(jobspec=SPEC), c)
    assert "failed status" in e.value.args[0]["msg"] and "failed_tg_allocs" not in e.value.args[0]


def test_no_wait(run):
    c = client()
    result = run(nomad_job, dict(jobspec=SPEC, wait=False), c)
    assert result["changed"] is True and "deployment" not in result
    c.evaluations.info.assert_not_called()


def test_one_source_for_identity(run):
    with pytest.raises(Fail, match="name is set on the module and ID in the job specification"):
        run(nomad_job, dict(jobspec=SPEC, name="web"), client())
    with pytest.raises(Fail, match="namespace is set on the module and Namespace"):
        run(nomad_job, dict(jobspec=dict(SPEC, Namespace="web"), namespace="web"), client())
    with pytest.raises(Fail, match="region is set on the module and Region"):
        run(nomad_job, dict(jobspec=dict(SPEC, Region="global"), region="global"), client())
    assert run(nomad_job, dict(jobspec=dict(SPEC, Namespace=""), namespace="web"), client())["changed"] is True


def test_absent(run):
    c = client(RUNNING)
    c.jobs.deregister.return_value = ("ev2", WriteMeta())
    result = run(nomad_job, dict(name="web", state="absent", purge=True), c)
    assert result["changed"] is True and result["diff"] == dict(before=RUNNING.to_json(), after={})
    c.jobs.deregister.assert_called_once_with("web", purge=True)
    stopped = client(Job(id="web", stop=True))
    stopped.jobs.deregister.return_value = ("ev2", WriteMeta())
    assert run(nomad_job, dict(name="web", state="absent"), stopped)["changed"] is False
    assert run(nomad_job, dict(name="web", state="absent", purge=True), stopped)["changed"] is True
    missing = mock.MagicMock()
    missing.jobs.info.side_effect = UnexpectedResponseError(404)
    assert run(nomad_job, dict(name="web", state="absent"), missing)["changed"] is False


def test_server_error_fails_with_status(run):
    c = client()
    c.jobs.plan.side_effect = UnexpectedResponseError(500, body="no datacenters")
    with pytest.raises(Fail) as e:
        run(nomad_job, dict(jobspec=SPEC), c)
    assert e.value.args[0]["status_code"] == 500 and "no datacenters" in e.value.args[0]["msg"]


def test_info(run):
    c = client(RUNNING)
    assert run(nomad_job_info, dict(name="web"), c)["jobs"] == [RUNNING.to_json()]
    missing = mock.MagicMock()
    missing.jobs.info.side_effect = UnexpectedResponseError(404)
    assert run(nomad_job_info, dict(name="web"), missing)["jobs"] == []
    c.jobs.list.return_value = ([RUNNING], QueryMeta())
    assert run(nomad_job_info, dict(), c)["jobs"] == [RUNNING.to_json()]
