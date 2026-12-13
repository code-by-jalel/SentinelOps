from .detectors import SecurityDetectors
from .events import send_security_event

if __name__ == "__main__":
    detector = SecurityDetectors(failed_login_threshold=5)
    event = None
    for _ in range(5):
        event = detector.record_failed_login(
            service="identity-service", username="demo-account", source_ip="192.0.2.10"
        ) or event
    assert event is not None
    print(send_security_event(event))
