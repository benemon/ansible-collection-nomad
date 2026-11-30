#!/usr/bin/python
# Copyright (c) 2026 Benjamin Holmes
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
from __future__ import annotations

DOCUMENTATION = r"""
module: nomad_job
short_description: Register or stop a Nomad job
version_added: 0.1.0
description:
  - Register a job from its specification, or stop it.
  - Whether a registration changes anything is decided by the server's plan endpoint, so an unchanged job reports no change.
  - The diff shows the job on the server before and the submitted document after.
  - A value is given in one place only. O(name), O(namespace) and O(region) fail the task when the specification
    also carries C(ID), C(Namespace) or C(Region); nothing is overridden and nothing is ignored. A document read back
    from the API carries all three, so it is registered without those options. A C(Namespace) or C(Region) in the
    specification is the one the job is read and planned in.
  - By default the module waits for the evaluation and, for a job with a deployment, for that deployment to finish, and
    fails when allocations cannot be placed or the deployment fails. As with C(nomad job run), when the registration has
    a deployment, that deployment decides, so allocations Nomad could not place at first and placed later from
    the blocked evaluation do not fail the task.
options:
  jobspec:
    description:
      - The job specification as HCL text, as a JSON document in text, or as the document itself.
      - HCL is converted by the server, so it must be valid for the server's version, and is registered with its
        source as the job's submission, the record C(nomad job run) keeps and the UI shows as the job spec. The
        document is the shape C(nomad job run -output) prints and the API documents.
      - Required when O(state=present).
    type: raw
  hcl_variables:
    description:
      - Values for the C(variable) blocks of an HCL specification, passed to the server's parse endpoint.
      - Only for HCL input; the task fails when O(jobspec) is a document. Values are strings, numbers, booleans or
        lists of those.
    type: dict
  name:
    description:
      - The job ID, for O(state=absent).
      - A specification carries its own ID, so O(name) cannot be set with O(jobspec).
    type: str
  state:
    description: Whether the job should be registered or stopped.
    type: str
    choices: [present, absent]
    default: present
  purge:
    description: With O(state=absent), remove the job from the server rather than leaving it stopped.
    type: bool
    default: false
  policy_override:
    description: Override soft-mandatory Sentinel policies. Enterprise.
    type: bool
    default: false
  wait:
    description:
      - Wait for the evaluation to complete and, when it names a deployment for this registration, for that deployment
        to reach a terminal status.
      - A deployment that does not end C(successful) fails the task. Allocations the evaluation could not place fail
        it at once when the registration has no deployment, as for a batch job or a job without an C(update) block;
        otherwise the deployment decides, so a job that can never be placed fails at O(timeout).
      - Registering a periodic or parameterized job creates no evaluation, so there is nothing to wait for.
    type: bool
    default: true
  timeout:
    description: Seconds to wait before giving up when O(wait=true).
    type: int
    default: 300
extends_documentation_fragment:
  - benemon.nomad.nomad
  - benemon.nomad.nomad.namespace
author:
  - Benjamin Holmes (@benemon)
"""

EXAMPLES = r"""
- name: Register a job from an HCL file and wait for its deployment
  benemon.nomad.nomad_job:
    jobspec: "{{ lookup('ansible.builtin.file', 'web.nomad.hcl') }}"

- name: Register a job from an HCL template
  benemon.nomad.nomad_job:
    jobspec: "{{ lookup('ansible.builtin.template', 'web.nomad.hcl.j2') }}"
    namespace: web

- name: Register an HCL specification that declares variables
  benemon.nomad.nomad_job:
    jobspec: "{{ lookup('ansible.builtin.file', 'web.nomad.hcl') }}"
    hcl_variables:
      count: 3
      image: nginx:1.27

- name: Register a job from its JSON document
  benemon.nomad.nomad_job:
    jobspec: "{{ lookup('ansible.builtin.file', 'web.json') }}"

- name: Stop and purge a job
  benemon.nomad.nomad_job:
    name: web
    state: absent
    purge: true
"""

RETURN = r"""
job:
  description:
    - The job as the Nomad API returns it, with the API's field names, after a write or when nothing changed.
    - In check mode, the submitted document.
  returned: when O(state=present)
  type: dict
eval_id:
  description: ID of the evaluation the change created; empty when it created none, as for a periodic or parameterized job.
  returned: when a write was made
  type: str
deployment:
  description: The deployment of this registration after waiting, as the API returns it.
  returned: when O(wait=true) and the registration has a deployment
  type: dict
"""

import json
import time
from datetime import timedelta

from ansible.module_utils.basic import AnsibleModule

from ansible_collections.benemon.nomad.plugins.module_utils.nomad import (
    NOMAD_ARGUMENT_SPEC,
    NOMAD_NAMESPACE_ARGUMENT_SPEC,
    nomad_client,
    nomad_errors,
    read_or_none,
)

try:
    from nomadpy import JobSubmission, QueryOptions
except ImportError:
    pass

WAIT = timedelta(seconds=10)
EVAL_DONE = ("complete", "failed", "canceled")
DEPLOYMENT_RUNNING = ("initializing", "running", "pending", "blocked", "unblocking", "paused")


def wait_for_eval(module, client, eval_id, deadline):
    index = 0
    while time.monotonic() < deadline:
        ev, qm = client.evaluations.info(eval_id, QueryOptions(wait_index=index, wait_time=WAIT))
        if ev.status in EVAL_DONE:
            if ev.status != "complete":
                module.fail_json(msg="evaluation %s %s: %s" % (eval_id, ev.status, ev.status_description))
            return ev
        index = qm.last_index
    module.fail_json(msg="evaluation %s did not complete within %d seconds" % (eval_id, module.params["timeout"]))


def wait_for_deployment(module, client, dep, ev, deadline):
    """wait_for_deployment waits for the registration's deployment, whose outcome overrides the evaluation's placement
    failures: Nomad can still place them from the blocked evaluation."""
    index = 0
    while dep.status in DEPLOYMENT_RUNNING:
        if time.monotonic() >= deadline:
            msg = "deployment %s did not finish within %d seconds" % (dep.id, module.params["timeout"])
            if ev.failed_tg_allocs:
                module.fail_json(msg="evaluation %s could not place every allocation; %s" % (ev.id, msg), deployment=dep.to_json(),
                                 failed_tg_allocs=ev.failed_tg_allocs, blocked_eval=ev.blocked_eval)
            module.fail_json(msg=msg, deployment=dep.to_json())
        dep, qm = client.deployments.info(dep.id, QueryOptions(wait_index=index, wait_time=WAIT))
        index = qm.last_index
    if dep.status != "successful":
        placement = dict(failed_tg_allocs=ev.failed_tg_allocs) if ev.failed_tg_allocs else {}
        module.fail_json(msg="deployment %s %s: %s" % (dep.id, dep.status, dep.status_description), deployment=dep.to_json(), **placement)
    return dep


def hcl_value(module, name, value):
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        # Nomad reads the variables as HCL, which would template ${ and %{ in a value.
        return json.dumps(value.replace("${", "$${").replace("%{", "%%{"))
    if isinstance(value, list) and not any(isinstance(v, (dict, list)) for v in value):
        return "[" + ", ".join(hcl_value(module, name, v) for v in value) + "]"
    module.fail_json(msg="hcl_variables.%s must be a string, number, boolean or a list of those" % name)


def document(module, client, jobspec, variables):
    """document returns the job document and, for HCL input, the submission that records its source."""
    if isinstance(jobspec, dict):
        doc = jobspec
    elif not isinstance(jobspec, str):
        module.fail_json(msg="jobspec must be HCL text, a JSON document as text, or the document itself")
    else:
        try:
            doc = json.loads(jobspec)
        except ValueError:
            hcl = "\n".join("%s = %s" % (name, hcl_value(module, name, value)) for name, value in (variables or {}).items())
            return client.jobs.parse_hcl(jobspec, variables=hcl).to_json(), JobSubmission(source=jobspec, format="hcl2", variables=hcl)
        if not isinstance(doc, dict):
            module.fail_json(msg="jobspec is JSON but not a job document")
    if variables:
        module.fail_json(msg="hcl_variables is set but jobspec is a document, not HCL")
    return doc, None


def main():
    module = AnsibleModule(
        argument_spec=dict(
            NOMAD_ARGUMENT_SPEC,
            **NOMAD_NAMESPACE_ARGUMENT_SPEC,
            jobspec=dict(type="raw"),
            hcl_variables=dict(type="dict"),
            name=dict(type="str"),
            state=dict(type="str", choices=["present", "absent"], default="present"),
            purge=dict(type="bool", default=False),
            policy_override=dict(type="bool", default=False),
            wait=dict(type="bool", default=True),
            timeout=dict(type="int", default=300),
        ),
        supports_check_mode=True,
        required_if=[["state", "absent", ["name"]], ["state", "present", ["jobspec"]]],
    )
    p = module.params
    client = nomad_client(module)
    deadline = time.monotonic() + p["timeout"]
    with nomad_errors(module):
        if p["state"] == "absent":
            current = read_or_none(lambda: client.jobs.info(p["name"]))
            if current is None or (current.stop and not p["purge"]):
                module.exit_json(changed=False)
            diff = dict(before=current.to_json(), after={})
            if module.check_mode:
                module.exit_json(changed=True, diff=diff)
            eval_id = client.jobs.deregister(p["name"], purge=p["purge"])[0]
            if p["wait"] and eval_id:
                ev = wait_for_eval(module, client, eval_id, deadline)
                if ev.failed_tg_allocs:
                    module.fail_json(msg="evaluation %s could not place every allocation" % eval_id, failed_tg_allocs=ev.failed_tg_allocs)
            module.exit_json(changed=True, eval_id=eval_id, diff=diff)

        job, submission = document(module, client, p["jobspec"], p["hcl_variables"])
        job_id = job.get("ID")
        if not job_id:
            module.fail_json(msg="the job specification has no ID")
        for option, key in (("name", "ID"), ("namespace", "Namespace"), ("region", "Region")):
            if p[option] and job.get(key):
                module.fail_json(msg="%s is set on the module and %s in the job specification; set one of them" % (option, key))
        if job.get("Namespace"):
            client.set_namespace(job["Namespace"])
        if job.get("Region"):
            client.set_region(job["Region"])

        current = read_or_none(lambda: client.jobs.info(job_id))
        plan = client.jobs.plan(job, diff=True, policy_override=p["policy_override"])[0]
        changed = plan.diff is None or plan.diff.type != "None"
        result = dict(changed=changed, diff=dict(before=current.to_json() if current else {}, after=job))
        if not changed or module.check_mode:
            module.exit_json(job=current.to_json() if current else job, **result)

        resp = client.jobs.register(job, policy_override=p["policy_override"], submission=submission)[0]
        result["eval_id"] = resp.eval_id
        if p["wait"] and resp.eval_id:
            ev = wait_for_eval(module, client, resp.eval_id, deadline)
            dep = read_or_none(lambda: client.deployments.info(ev.deployment_id)) if ev.deployment_id else None
            if dep is not None and dep.job_spec_modify_index == resp.job_modify_index:
                result["deployment"] = wait_for_deployment(module, client, dep, ev, deadline).to_json()
            if ev.failed_tg_allocs and "deployment" not in result:
                module.fail_json(msg="evaluation %s could not place every allocation" % ev.id, failed_tg_allocs=ev.failed_tg_allocs,
                                 blocked_eval=ev.blocked_eval)
        current = client.jobs.info(job_id)[0]
        module.exit_json(job=current.to_json(), **result)


if __name__ == "__main__":
    main()
