import pytest
from pydantic import ValidationError

from core.config.broadcast import BroadcastConfig


def test_defaults_are_consistent() -> None:
    config = BroadcastConfig()

    assert config.heartbeat_interval_seconds < config.takeover_lease_seconds
    assert config.max_transient_pause_seconds <= config.takeover_lease_seconds
    assert config.abort_min_samples <= config.batch_size


def test_heartbeat_must_stay_below_the_lease() -> None:
    with pytest.raises(ValidationError):
        BroadcastConfig(heartbeat_interval_seconds=120, takeover_lease_seconds=120)


def test_transient_pause_must_not_outlive_the_lease() -> None:
    with pytest.raises(ValidationError):
        BroadcastConfig(max_transient_pause_seconds=300, takeover_lease_seconds=120)


def test_abort_samples_must_fit_into_a_batch() -> None:
    with pytest.raises(ValidationError):
        BroadcastConfig(abort_min_samples=50, batch_size=20)
