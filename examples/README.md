# Examples

Each playbook here runs on its own against a Nomad cluster and removes what
it created at the end, so it can be run repeatedly. The
[Examples](https://benemon.github.io/ansible-collection-nomad/branch/main/docsite/examples.html)
guide lists the variables the playbooks take and shows how to run them.

> [!WARNING]
> Two playbooks act on the whole cluster. `node-maintenance.yml` drains the
> first ready client node, and the allocations on it move to other nodes.
> `enterprise-governance.yml` creates a `submit-job` Sentinel policy. Until
> the playbook deletes it, the policy applies to every job submitted to the
> cluster.

| Playbook | What it does |
|---|---|
| `namespace-onboarding.yml` | Creates a namespace, an ACL policy scoped to it, a role, and a client token stored in a Nomad variable |
| `deploy-job.yml` | Registers a service job rendered from `templates/web.nomad.hcl.j2`, waits for the deployment, reads it back, scales it by re-registering, then stops and purges it |
| `node-maintenance.yml` | Drains the first ready client node, waits for its allocations to move, then stops the drain and marks it eligible |
| `secrets-rotation.yml` | Writes a new password to a Nomad variable and renders it into a file through the `nomad_variable` lookup |
| `enterprise-governance.yml` | Applies a quota to a namespace, adds a soft-mandatory Sentinel policy and registers a job that overrides it; skips the Enterprise steps on a Community server |
