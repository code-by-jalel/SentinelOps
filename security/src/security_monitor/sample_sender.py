from .events import build_security_event, send_security_event

if __name__ == "__main__":
    event = build_security_event("FAILED_LOGIN_BURST", "identity-service", "HIGH", "Repeated failed login attempts detected", {"attempts": 12, "window_seconds": 60, "source_ip": "192.0.2.10"})
    print(send_security_event(event))
