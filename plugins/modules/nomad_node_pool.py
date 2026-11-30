#!/usr/bin/python
# Copyright (c) 2026 Benjamin Holmes
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
from __future__ import annotations

DOCUMENTATION = r"""
module: nomad_node_pool
short_description: Manage a Nomad node pool
version_added: 0.1.0
description:
  - Create, update or delete a node pool.
  - Only the options that are set are compared and written; an option left out keeps its current value on the server.
  - The built-in pools V(default) and V(all) cannot be deleted.
options:
  name:
    description: Name of the node pool.
    type: str
    required: true
  description:
    description: Description of the node pool.
    type: str
  meta:
    description: Arbitrary key-value metadata.
    type: dict
  node_identity_ttl:
    description: Lifetime of the identities issued to nodes in the pool, as a Nomad duration such as V(24h) or V(30m).
    type: str
  scheduler_configuration:
    description: Scheduler settings for the pool. Enterprise.
    type: dict
    suboptions:
      scheduler_algorithm:
        description: Algorithm used to place allocations on nodes in the pool.
        type: str
        choices: [binpack, spread]
      memory_oversubscription_enabled:
        description: Allow tasks to use more memory than they reserve.
        type: bool
  batch_queue:
    description:
      - Batch job queue for the pool. Experimental in Nomad 2.1; Community and Enterprise.
      - Left out, the pool's queue is kept as it is. Set, the queue is replaced as a whole, so a sub-option left out is sent as
        zero rather than kept.
      - The built-in pools V(default) and V(all) cannot have a queue; Nomad refuses the write.
    type: dict
    suboptions:
      type:
        description:
          - V(fifo) queues jobs in submission order, V(dynamic_priority) orders them by O(batch_queue.dynamic_priority), and
            V(none) removes the queue.
        type: str
        required: true
        choices: [fifo, dynamic_priority, none]
      constraint_timeout:
        description:
          - How long the queue waits on a job whose evaluation is blocked by a constraint failure, counted from when the blocked
            evaluation was created, as a Nomad duration such as V(5m). Zero waits without limit.
          - Not valid with O(batch_queue.type=none).
        type: str
      dynamic_priority:
        description:
          - Priority settings. Required with O(batch_queue.type=dynamic_priority) and valid only with it.
        type: dict
        suboptions:
          calc_interval:
            description: How often priorities are recalculated, as a Nomad duration. Nomad's default, V(30s), when left out.
            type: str
          tenant_fairshare:
            description: Fair share of resources between tenants.
            type: dict
            required: true
            suboptions:
              tenant_type:
                description: What identifies a tenant.
                type: str
                required: true
                choices: [namespace, metadata]
              metadata_key:
                description: Job metadata key that names the tenant. Required with O(batch_queue.dynamic_priority.tenant_fairshare.tenant_type=metadata).
                type: str
              cpu_weight:
                description: Weight of a tenant's CPU usage.
                type: int
              memory_weight:
                description: Weight of a tenant's memory usage.
                type: int
              exclude_alloc_statuses:
                description: Allocation client statuses left out of a tenant's usage.
                type: list
                elements: str
          age:
            description: Priority gained by waiting.
            type: dict
            suboptions:
              weight:
                description: Weight of a job's age.
                type: int
              max:
                description: Age at which a job gains the full O(batch_queue.dynamic_priority.age.weight), as a Nomad duration.
                type: str
          job_size:
            description: Extra priority for jobs that ask for fewer resources.
            type: dict
            suboptions:
              cpu_weight:
                description: Weight of a job's CPU ask. Nomad requires O(batch_queue.dynamic_priority.job_size.cpu_max) when it is above zero.
                type: int
              cpu_max:
                description:
                  - Total CPU the job asks for (each task's CPU times its group's count), in MHz, at or above which the job gets
                    none of the CPU weight. Below it, the job's share of the weight grows linearly as the ask shrinks.
                type: int
              memory_weight:
                description: Weight of a job's memory ask. Nomad requires O(batch_queue.dynamic_priority.job_size.memory_max) when it is above zero.
                type: int
              memory_max:
                description:
                  - Total memory the job asks for (each task's memory times its group's count), in MB, at or above which the job
                    gets none of the memory weight. Below it, the job's share of the weight grows linearly as the ask shrinks.
                type: int
  state:
    description: Whether the node pool should exist.
    type: str
    choices: [present, absent]
    default: present
extends_documentation_fragment:
  - benemon.nomad.nomad
author:
  - Benjamin Holmes (@benemon)
"""

EXAMPLES = r"""
- name: Create a node pool
  benemon.nomad.nomad_node_pool:
    name: gpu
    description: GPU nodes
    meta:
      tier: compute
    node_identity_ttl: 12h

- name: Spread allocations across the pool (Enterprise)
  benemon.nomad.nomad_node_pool:
    name: gpu
    scheduler_configuration:
      scheduler_algorithm: spread

- name: Queue batch jobs in submission order
  benemon.nomad.nomad_node_pool:
    name: batch
    batch_queue:
      type: fifo
      constraint_timeout: 5m

- name: Order queued batch jobs by tenant fair share and age
  benemon.nomad.nomad_node_pool:
    name: batch
    batch_queue:
      type: dynamic_priority
      dynamic_priority:
        tenant_fairshare:
          tenant_type: namespace
          cpu_weight: 2
          memory_weight: 1
        age:
          weight: 1
          max: 1h

- name: Remove the pool's batch queue
  benemon.nomad.nomad_node_pool:
    name: batch
    batch_queue:
      type: none

- name: Delete the node pool
  benemon.nomad.nomad_node_pool:
    name: gpu
    state: absent
"""

RETURN = r"""
node_pool:
  description: The node pool as the Nomad API returns it, with the API's field names.
  returned: when O(state=present)
  type: dict
  sample:
    Name: gpu
    Description: GPU nodes
    Meta:
      tier: compute
    NodeIdentityTTL: 12h0m0s
    SchedulerConfiguration: null
    BatchQueueConfig:
      ConstraintTimeout: 300000000000
      Fifo: {}
      DynamicPriority: null
    CreateIndex: 12
    ModifyIndex: 12
"""

import dataclasses

from ansible.module_utils.basic import AnsibleModule

from ansible_collections.benemon.nomad.plugins.module_utils.nomad import (
    NOMAD_ARGUMENT_SPEC,
    apply_options,
    differs,
    nomad_client,
    nomad_errors,
    read_or_none,
)

try:
    from nomadpy import BatchQueueConfig, DynamicQueueConfig, FifoQueueConfig, NodePool
    from nomadpy.models import parse_duration
except ImportError:
    pass

RESOURCE_SPEC = dict(
    name=dict(type="str", required=True),
    description=dict(type="str"),
    meta=dict(type="dict"),
    node_identity_ttl=dict(type="str"),
    scheduler_configuration=dict(
        type="dict",
        options=dict(
            scheduler_algorithm=dict(type="str", choices=["binpack", "spread"]),
            memory_oversubscription_enabled=dict(type="bool"),
        ),
    ),
    batch_queue=dict(
        type="dict",
        options=dict(
            type=dict(type="str", required=True, choices=["fifo", "dynamic_priority", "none"]),
            constraint_timeout=dict(type="str"),
            dynamic_priority=dict(
                type="dict",
                options=dict(
                    calc_interval=dict(type="str"),
                    tenant_fairshare=dict(
                        type="dict",
                        required=True,
                        options=dict(
                            tenant_type=dict(type="str", required=True, choices=["namespace", "metadata"]),
                            metadata_key=dict(type="str", no_log=False),
                            cpu_weight=dict(type="int"),
                            memory_weight=dict(type="int"),
                            exclude_alloc_statuses=dict(type="list", elements="str"),
                        ),
                        required_if=[("tenant_type", "metadata", ["metadata_key"])],
                    ),
                    age=dict(type="dict", options=dict(weight=dict(type="int"), max=dict(type="str"))),
                    job_size=dict(
                        type="dict",
                        options=dict(cpu_weight=dict(type="int"), cpu_max=dict(type="int"), memory_weight=dict(type="int"), memory_max=dict(type="int")),
                    ),
                ),
            ),
        ),
    ),
)

# Nomad's DynamicQueueConfig.Canonicalize stores 30s when calc_interval is zero.
DEFAULT_CALC_INTERVAL = 30 * 10**9


def batch_queue_mismatch(queue):
    """batch_queue_mismatch names a setting the chosen queue type cannot use, which Nomad would never see."""
    if (queue["type"] == "dynamic_priority") != (queue["dynamic_priority"] is not None):
        if queue["type"] == "dynamic_priority":
            return "batch_queue.type dynamic_priority needs batch_queue.dynamic_priority"
        return "batch_queue.dynamic_priority cannot be used with batch_queue.type %s" % queue["type"]
    if queue["type"] == "none" and queue["constraint_timeout"] is not None:
        return "batch_queue.constraint_timeout cannot be used with batch_queue.type none"
    return None


def batch_queue_config(queue):
    if queue["type"] == "none":
        return None
    timeout = parse_duration(queue["constraint_timeout"]) if queue["constraint_timeout"] is not None else 0
    if queue["type"] == "fifo":
        return BatchQueueConfig(constraint_timeout=timeout, fifo=FifoQueueConfig())
    priority = dict(queue["dynamic_priority"])
    interval = parse_duration(priority["calc_interval"]) if priority["calc_interval"] is not None else 0
    priority["calc_interval"] = interval or DEFAULT_CALC_INTERVAL
    if priority["age"] is not None and priority["age"]["max"] is not None:
        priority["age"] = dict(priority["age"], max=parse_duration(priority["age"]["max"]))
    return BatchQueueConfig(constraint_timeout=timeout, dynamic_priority=apply_options(None, DynamicQueueConfig, priority))


def main():
    module = AnsibleModule(
        argument_spec=dict(NOMAD_ARGUMENT_SPEC, state=dict(type="str", choices=["present", "absent"], default="present"), **RESOURCE_SPEC),
        supports_check_mode=True,
    )
    client = nomad_client(module)
    name = module.params["name"]
    with nomad_errors(module):
        current = read_or_none(lambda: client.node_pools.info(name))
        before = current.to_json() if current else {}

        if module.params["state"] == "absent":
            if current is None:
                module.exit_json(changed=False)
            if not module.check_mode:
                client.node_pools.delete(name)
            module.exit_json(changed=True, diff=dict(before=before, after={}))

        queue = module.params["batch_queue"]
        queue_config = None
        if queue is not None:
            mismatch = batch_queue_mismatch(queue)
            if mismatch:
                module.fail_json(msg=mismatch)
            queue_config = batch_queue_config(queue)
        options = {k: module.params[k] for k in RESOURCE_SPEC if k != "batch_queue"}
        if options["node_identity_ttl"] is not None:
            options["node_identity_ttl"] = parse_duration(options["node_identity_ttl"])
        wanted = apply_options(current, NodePool, options)
        if queue is not None:
            wanted = dataclasses.replace(wanted, batch_queue_config=queue_config)
        changed = current is None or differs(current, wanted)
        if changed and not module.check_mode:
            client.node_pools.register(wanted)
            wanted = client.node_pools.info(name)[0]
            if queue_config is not None and wanted.batch_queue_config is None:
                module.fail_json(msg="the server did not return the batch queue it was sent; batch_queue needs Nomad 2.1 or later")
        module.exit_json(changed=changed, node_pool=wanted.to_json(), diff=dict(before=before, after=wanted.to_json()))


if __name__ == "__main__":
    main()
