"""Event topics that wake broker streams."""

from apps.events import notify


def broker_topic(connection_id) -> str:
    return f"broker:{connection_id}"


def notify_broker_changed(connection_id) -> None:
    """Wake streams that watch this broker connection."""
    notify(broker_topic(connection_id))
