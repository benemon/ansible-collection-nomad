from unittest import mock

import pytest
from nomadpy import (
    AgeConfig,
    BatchQueueConfig,
    DynamicQueueConfig,
    FifoQueueConfig,
    NodePool,
    NodePoolSchedulerConfiguration,
    QueryMeta,
    TenantFairshareConfig,
    UnexpectedResponseError,
    WriteMeta,
)

from ansible_collections.benemon.nomad.plugins.modules import nomad_node_pool, nomad_node_pool_info

from .conftest import Fail

HOUR = 3600 * 10**9
GPU = NodePool(name="gpu", description="GPU nodes", meta={"tier": "compute"}, node_identity_ttl=24 * HOUR, create_index=5, modify_index=5)


def client(existing=None):
    c = mock.MagicMock()
    if existing is None:
        c.node_pools.info.side_effect = UnexpectedResponseError(404, body="node pool not found")
    else:
        c.node_pools.info.return_value = (existing, QueryMeta())
    c.node_pools.register.return_value = WriteMeta()
    return c


def test_create(run):
    c = client()
    c.node_pools.info.side_effect = [UnexpectedResponseError(404), (GPU, QueryMeta())]
    result = run(nomad_node_pool, dict(name="gpu", description="GPU nodes", meta=dict(tier="compute"), node_identity_ttl="1h"), c)
    assert result["changed"] is True
    sent = c.node_pools.register.call_args.args[0]
    assert sent == NodePool(name="gpu", description="GPU nodes", meta={"tier": "compute"}, node_identity_ttl=HOUR)
    assert result["node_pool"]["CreateIndex"] == 5
    assert result["diff"]["before"] == {}


def test_unchanged_when_set_options_match(run):
    c = client(GPU)
    result = run(nomad_node_pool, dict(name="gpu", meta=dict(tier="compute"), node_identity_ttl="24h"), c)
    assert result["changed"] is False
    c.node_pools.register.assert_not_called()


def test_update_keeps_unset_fields(run):
    c = client(GPU)
    result = run(nomad_node_pool, dict(name="gpu", scheduler_configuration=dict(scheduler_algorithm="spread")), c)
    assert result["changed"] is True
    sent = c.node_pools.register.call_args.args[0]
    assert sent.scheduler_configuration == NodePoolSchedulerConfiguration(scheduler_algorithm="spread")
    assert sent.meta == GPU.meta and sent.node_identity_ttl == 24 * HOUR


def test_check_mode_writes_nothing(run):
    c = client(GPU)
    result = run(nomad_node_pool, dict(name="gpu", description="Accelerators"), c, check_mode=True)
    assert result["changed"] is True and result["node_pool"]["Description"] == "Accelerators"
    c.node_pools.register.assert_not_called()


def test_absent(run):
    c = client(GPU)
    assert run(nomad_node_pool, dict(name="gpu", state="absent"), c)["changed"] is True
    c.node_pools.delete.assert_called_once_with("gpu")
    assert run(nomad_node_pool, dict(name="gpu", state="absent"), client())["changed"] is False


def test_server_error_fails_with_status(run):
    c = client(GPU)
    c.node_pools.register.side_effect = UnexpectedResponseError(500, body='Feature "Node Pools Governance" is unlicensed')
    with pytest.raises(Fail) as e:
        run(nomad_node_pool, dict(name="gpu", scheduler_configuration=dict(scheduler_algorithm="spread")), c)
    assert e.value.args[0]["status_code"] == 500 and "unlicensed" in e.value.args[0]["msg"]


def test_invalid_duration_fails(run):
    with pytest.raises(Fail) as e:
        run(nomad_node_pool, dict(name="gpu", node_identity_ttl="soon"), client(GPU))
    assert "invalid duration" in e.value.args[0]["msg"]


def test_info(run):
    c = client(GPU)
    assert run(nomad_node_pool_info, dict(name="gpu"), c)["node_pools"] == [GPU.to_json()]
    assert run(nomad_node_pool_info, dict(name="gpu"), client())["node_pools"] == []
    c.node_pools.list.return_value = ([GPU], QueryMeta())
    assert run(nomad_node_pool_info, dict(), c)["node_pools"] == [GPU.to_json()]


SECOND = 10**9
FIFO = BatchQueueConfig(fifo=FifoQueueConfig())
NAMESPACE_SHARE = dict(tenant_fairshare=dict(tenant_type="namespace"))
DYNAMIC = BatchQueueConfig(dynamic_priority=DynamicQueueConfig(calc_interval=30 * SECOND, tenant_fairshare=TenantFairshareConfig(tenant_type="namespace")))
BATCH = NodePool(name="batch", description="Batch", create_index=7, modify_index=7)


def pool(queue):
    return NodePool(name="batch", description="Batch", batch_queue_config=queue, create_index=7, modify_index=7)


def written(existing, after):
    """written returns a client whose pool reads as existing, then as after once registered."""
    c = client(existing)
    c.node_pools.info.side_effect = [(existing, QueryMeta()), (after, QueryMeta())]
    return c


def test_queue_fifo_on_pool_without_queue(run):
    c = written(BATCH, pool(FIFO))
    result = run(nomad_node_pool, dict(name="batch", batch_queue=dict(type="fifo")), c)
    assert result["changed"] is True
    assert c.node_pools.register.call_args.args[0].batch_queue_config == FIFO


def test_queue_fifo_unchanged_does_not_write(run):
    c = client(pool(FIFO))
    assert run(nomad_node_pool, dict(name="batch", batch_queue=dict(type="fifo")), c)["changed"] is False
    c.node_pools.register.assert_not_called()


def test_queue_fifo_to_dynamic_priority(run):
    c = written(pool(FIFO), pool(DYNAMIC))
    run(nomad_node_pool, dict(name="batch", batch_queue=dict(type="dynamic_priority", dynamic_priority=NAMESPACE_SHARE)), c)
    assert c.node_pools.register.call_args.args[0].batch_queue_config == DYNAMIC


def test_queue_dynamic_priority_to_fifo(run):
    c = written(pool(DYNAMIC), pool(FIFO))
    run(nomad_node_pool, dict(name="batch", batch_queue=dict(type="fifo")), c)
    assert c.node_pools.register.call_args.args[0].batch_queue_config == FIFO


def test_queue_dynamic_priority_default_calc_interval_converges(run):
    c = client(pool(DYNAMIC))
    result = run(nomad_node_pool, dict(name="batch", batch_queue=dict(type="dynamic_priority", dynamic_priority=NAMESPACE_SHARE)), c)
    assert result["changed"] is False
    c.node_pools.register.assert_not_called()


def test_queue_durations_sent_as_nanoseconds(run):
    queue = dict(type="dynamic_priority", constraint_timeout="5m", dynamic_priority=dict(calc_interval="1m", age=dict(weight=1, max="1h"), **NAMESPACE_SHARE))
    c = written(BATCH, pool(DYNAMIC))
    run(nomad_node_pool, dict(name="batch", batch_queue=queue), c)
    sent = c.node_pools.register.call_args.args[0].batch_queue_config
    assert sent.constraint_timeout == 300 * SECOND
    assert sent.dynamic_priority.calc_interval == 60 * SECOND
    assert sent.dynamic_priority.age == AgeConfig(weight=1, max=3600 * SECOND)


def test_queue_none_removes_queue(run):
    c = written(pool(FIFO), BATCH)
    result = run(nomad_node_pool, dict(name="batch", batch_queue=dict(type="none")), c)
    assert result["changed"] is True
    assert c.node_pools.register.call_args.args[0].batch_queue_config is None


def test_queue_none_on_pool_without_queue_is_unchanged(run):
    c = client(BATCH)
    assert run(nomad_node_pool, dict(name="batch", batch_queue=dict(type="none")), c)["changed"] is False
    c.node_pools.register.assert_not_called()


def test_queue_omitted_keeps_queue(run):
    c = written(pool(DYNAMIC), pool(DYNAMIC))
    run(nomad_node_pool, dict(name="batch", description="Batch jobs"), c)
    sent = c.node_pools.register.call_args.args[0]
    assert sent.description == "Batch jobs" and sent.batch_queue_config == DYNAMIC


@pytest.mark.parametrize("queue", [dict(), dict(constraint_timeout="5m")])
def test_queue_needs_type(run, queue):
    c = client(pool(FIFO))
    with pytest.raises(Fail) as e:
        run(nomad_node_pool, dict(name="batch", batch_queue=queue), c)
    assert "missing required arguments: type" in e.value.args[0]["msg"]
    c.node_pools.register.assert_not_called()


def test_queue_metadata_tenant_needs_key(run):
    queue = dict(type="dynamic_priority", dynamic_priority=dict(tenant_fairshare=dict(tenant_type="metadata")))
    with pytest.raises(Fail) as e:
        run(nomad_node_pool, dict(name="batch", batch_queue=queue), client(BATCH))
    assert "metadata_key" in e.value.args[0]["msg"]


@pytest.mark.parametrize("existing,queue,named", [
    (pool(FIFO), dict(type="fifo", dynamic_priority=NAMESPACE_SHARE), "batch_queue.dynamic_priority cannot be used with batch_queue.type fifo"),
    (pool(FIFO), dict(type="none", dynamic_priority=NAMESPACE_SHARE), "batch_queue.dynamic_priority cannot be used with batch_queue.type none"),
    (BATCH, dict(type="none", constraint_timeout="5m"), "batch_queue.constraint_timeout cannot be used with batch_queue.type none"),
    (pool(FIFO), dict(type="dynamic_priority", dynamic_priority=None), "batch_queue.type dynamic_priority needs batch_queue.dynamic_priority"),
    (pool(FIFO), dict(type="dynamic_priority"), "batch_queue.type dynamic_priority needs batch_queue.dynamic_priority"),
])
def test_queue_settings_must_match_type(run, existing, queue, named):
    c = client(existing)
    with pytest.raises(Fail) as e:
        run(nomad_node_pool, dict(name="batch", batch_queue=queue), c)
    assert e.value.args[0]["msg"] == named
    c.node_pools.register.assert_not_called()


def test_queue_server_validation_surfaces(run):
    c = client(BATCH)
    c.node_pools.register.side_effect = UnexpectedResponseError(400, body='invalid node pool "batch": cpu_max must be set if cpu_weight is set')
    queue = dict(type="dynamic_priority", dynamic_priority=dict(job_size=dict(cpu_weight=1), **NAMESPACE_SHARE))
    with pytest.raises(Fail) as e:
        run(nomad_node_pool, dict(name="batch", batch_queue=queue), c)
    assert e.value.args[0]["status_code"] == 400 and "cpu_max" in e.value.args[0]["msg"]


def test_queue_not_stored_fails_naming_nomad_2_1(run):
    c = written(BATCH, BATCH)
    with pytest.raises(Fail) as e:
        run(nomad_node_pool, dict(name="batch", batch_queue=dict(type="fifo")), c)
    assert "needs Nomad 2.1 or later" in e.value.args[0]["msg"]


def test_queue_check_mode_writes_nothing(run):
    c = client(pool(FIFO))
    result = run(nomad_node_pool, dict(name="batch", batch_queue=dict(type="none")), c, check_mode=True)
    assert result["changed"] is True and result["node_pool"]["BatchQueueConfig"] is None
    c.node_pools.register.assert_not_called()


def test_queue_invalid_duration_fails(run):
    with pytest.raises(Fail) as e:
        run(nomad_node_pool, dict(name="batch", batch_queue=dict(type="fifo", constraint_timeout="soon")), client(BATCH))
    assert "invalid duration" in e.value.args[0]["msg"]


def test_queue_on_create(run):
    c = client()
    c.node_pools.info.side_effect = [UnexpectedResponseError(404), (pool(FIFO), QueryMeta())]
    result = run(nomad_node_pool, dict(name="batch", description="Batch", batch_queue=dict(type="fifo")), c)
    assert result["changed"] is True
    assert c.node_pools.register.call_args.args[0] == NodePool(name="batch", description="Batch", batch_queue_config=FIFO)
