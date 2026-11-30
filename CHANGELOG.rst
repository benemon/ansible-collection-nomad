===========================
benemon.nomad Release Notes
===========================

.. contents:: Topics

v0.5.1
======

Release Summary
---------------

Bugfix release: ``nomad_namespace`` requires each selection block's ``default`` and refuses ``allowed`` with ``denied``, as Nomad Enterprise does, and ``nomad_allocation_info`` lists a job's allocations for any job ID, including one containing a double quote.

Bugfixes
--------

- nomad_allocation_info - O(job) reads the job's own allocations endpoint instead of a filter expression, so a job ID containing a double quote (which Nomad accepts) no longer fails with "invalid syntax"; with O(node_id) as well, the job's allocations are narrowed to the node.
- nomad_namespace - O(node_pool_configuration), O(vault_configuration) and O(consul_configuration) now require their C(default) and refuse C(allowed) with C(denied) before contacting the server; Nomad Enterprise refuses both (HTTP 500), and the documentation already called the lists mutually exclusive.

v0.5.0
======

Release Summary
---------------

Node pool batch queues: ``nomad_node_pool`` sets, switches and removes Nomad 2.1's experimental batch job queue. ``nomad_job`` lets the registration's deployment decide placement failures, as ``nomad job run`` does; ``nomad_node`` treats a completed drain as drained; and the collection requires nomadpy 0.4.0. The documentation is corrected against the code and restructured.

Minor Changes
-------------

- nomad_allocation - a stop returns the allocation before and after it as the diff; a restart and a signal return no diff, as documented.
- nomad_node_pool - add O(batch_queue) for Nomad 2.1's experimental batch job queue (https://github.com/benemon/ansible-collection-nomad/issues/35).

Security Fixes
--------------

- nomad_exec connection - the collection now requires nomadpy 0.4.0, whose exec handshake no longer writes the ACL token or basic-auth credentials to DEBUG logs, and whose client configuration no longer prints basic-auth userinfo from the address in its repr.

Bugfixes
--------

- nomad_acl_token - the README said the token secret is returned once, at creation; every run that finds or creates the token returns it, as the Secrets guide states.
- nomad_allocation - the documentation said a stop acts only on a running allocation and that RV(allocation) is absent for a missing allocation; a stop acts on any allocation whose client status is not complete, failed or lost, and RV(allocation) is null for a missing one.
- nomad_allocation_info - a job or node ID containing a backslash is matched; the filter now quotes the value as a string literal.
- nomad_job - O(hcl_variables) values are passed literally; Nomad read them as HCL, so a value containing C(${) failed the parse and one containing C(%{) was evaluated as a template.
- nomad_job - the documentation said check mode returns the submitted document as RV(job); it returns the job as the server holds it when the job exists.
- nomad_job - with O(wait=true), allocations the registration's evaluation could not place no longer fail the task while the registration's deployment is still running; the deployment decides, as with C(nomad job run). A job with a deployment that can never be placed now fails at O(timeout) instead of at once.
- nomad_node - O(drain=true) no longer starts a new drain on a node whose last drain completed and that is still ineligible; a node made eligible since its drain, or whose last drain was canceled, is drained again.
- the plugin requirements named nomadpy 0.2.0 or newer; the collection needs nomadpy 0.3.0 or newer, as requirements.txt states.

v0.4.0
======

Release Summary
---------------

Dynamic host volumes: ``nomad_volume`` creates, updates, registers and deletes volumes, including waiting until a volume is ready for scheduling; ``nomad_volume_info`` reads them.

New Modules
-----------

- benemon.nomad.nomad_volume - Manage a Nomad dynamic host volume.
- benemon.nomad.nomad_volume_info - Read Nomad dynamic host volumes.

v0.3.2
======

Bugfixes
--------

- nomad_node_pool - changing a node pool on Nomad 2.1 or later no longer removes the pool's batch job queue configuration; the collection now requires nomadpy 0.3.0 or later, which carries the field.

v0.3.1
======

Release Summary
---------------

Bugfix release: ``nomad_job`` no longer fails waiting on an evaluation when it registers a periodic or parameterized
job, which creates none.

Bugfixes
--------

- nomad_job - registering a periodic or parameterized job with O(wait=true) no longer fails looking up an evaluation that does not exist (https://github.com/benemon/ansible-collection-nomad/issues/28).

v0.3.0
======

Release Summary
---------------

Exec fixes: the ``nomad_exec`` connection no longer bounds an unset exec timeout at the connection
timeout keyword's 10 seconds; its timeout variable is renamed ``ansible_nomad_exec_timeout``, which is a
breaking change. The exec guide records that modules do not run in tasks on the podman driver.

Breaking Changes / Porting Guide
--------------------------------

- nomad_exec connection - the exec timeout variable ``ansible_nomad_timeout`` is renamed ``ansible_nomad_exec_timeout``, matching the option name ``exec_timeout``.

Bugfixes
--------

- nomad_exec connection - with no timeout set, a wait for the exec connection or for output was documented as having no bound but stopped after the connection timeout keyword's 10 seconds, so a command silent for longer failed (https://github.com/benemon/ansible-collection-nomad/issues/18).

Known Issues
------------

- nomad_exec connection - modules do not run in tasks on the podman driver, whose exec sessions never deliver the end of stdin; only ``ansible.builtin.raw`` works there (https://github.com/benemon/ansible-collection-nomad/issues/17).

v0.2.0
======

Release Summary
---------------

Inventory, exec and allocation control: the ``nomad`` inventory plugin lists client nodes, server members and
running allocations with every address the API attaches to them; the ``nomad_exec`` connection plugin runs tasks
inside an allocation's task over the exec API; ``nomad_allocation`` and ``nomad_allocation_info`` restart, signal,
stop and read allocations and their task logs. Requires nomadpy 0.2.0 with its ``exec`` extra and Python 3.11.

Minor Changes
-------------

- The collection requires nomadpy 0.2.0 or newer with its ``exec`` extra, which installs the ``websockets`` package the connection plugin uses, and Python 3.11 or newer.

New Plugins
-----------

Connection
~~~~~~~~~~

- benemon.nomad.nomad_exec - Run tasks inside a task of a Nomad allocation.

Inventory
~~~~~~~~~

- benemon.nomad.nomad - Nomad client nodes, server members and allocations as hosts.

New Modules
-----------

- benemon.nomad.nomad_allocation - Restart, signal or stop a Nomad allocation.
- benemon.nomad.nomad_allocation_info - Read Nomad allocations and their task logs.

v0.1.0
======

Release Summary
---------------

First release of the ``benemon.nomad`` collection: modules and ``_info`` twins for jobs, namespaces, node pools,
nodes, variables, ACL policies, roles and tokens, quotas and Sentinel policies, and a lookup for variables,
all over the Nomad HTTP API through nomadpy.

Minor Changes
-------------

- Added end-to-end example playbooks under ``examples/`` and an Examples guide page that walks them.

New Plugins
-----------

Lookup
~~~~~~

- benemon.nomad.nomad_variable - Read a Nomad variable.

New Modules
-----------

- benemon.nomad.nomad_acl_policy - Manage a Nomad ACL policy.
- benemon.nomad.nomad_acl_policy_info - Read Nomad ACL policies.
- benemon.nomad.nomad_acl_role - Manage a Nomad ACL role.
- benemon.nomad.nomad_acl_role_info - Read Nomad ACL roles.
- benemon.nomad.nomad_acl_token - Manage a Nomad ACL token.
- benemon.nomad.nomad_acl_token_info - Read Nomad ACL tokens.
- benemon.nomad.nomad_job - Register or stop a Nomad job.
- benemon.nomad.nomad_job_info - Read Nomad jobs.
- benemon.nomad.nomad_namespace - Manage a Nomad namespace.
- benemon.nomad.nomad_namespace_info - Read Nomad namespaces.
- benemon.nomad.nomad_node - Set the scheduling eligibility or drain of a Nomad node.
- benemon.nomad.nomad_node_info - Read Nomad client nodes.
- benemon.nomad.nomad_node_pool - Manage a Nomad node pool.
- benemon.nomad.nomad_node_pool_info - Read Nomad node pools.
- benemon.nomad.nomad_quota - Manage a Nomad quota specification.
- benemon.nomad.nomad_quota_info - Read Nomad quota specifications.
- benemon.nomad.nomad_sentinel_policy - Manage a Nomad Sentinel policy.
- benemon.nomad.nomad_sentinel_policy_info - Read Nomad Sentinel policies.
- benemon.nomad.nomad_variable - Manage a Nomad variable.
- benemon.nomad.nomad_variable_info - Read Nomad variables.
