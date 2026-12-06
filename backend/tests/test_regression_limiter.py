"""Regresión: los intentos de login concurrentes no deben pasar el límite ni subcontarlo."""

from threading import Barrier, Thread

from app import auth

THREADS = 8


def test_concurrent_attempts_never_exceed_the_limit():
    barrier = Barrier(THREADS)

    def clock():
        barrier.wait(timeout=5)
        return 1000.0

    limiter = auth.LoginLimiter(clock=clock)
    waits = []

    def attempt():
        waits.append(limiter.attempt(" Usuario@Ateneo.cu", "203.0.113.7"))

    threads = [Thread(target=attempt) for _ in range(THREADS)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=5)
        assert not thread.is_alive()

    # Con 8 a la vez solo pasan 5 (antes los 8 veían el contador bajo el límite).
    assert waits.count(0) == auth.LOGIN_MAX_ATTEMPTS == 5
    assert limiter.failures["email:usuario@ateneo.cu|203.0.113.7"][1] == auth.LOGIN_MAX_ATTEMPTS
    assert limiter.failures["ip:203.0.113.7"][1] == auth.LOGIN_MAX_ATTEMPTS


def test_account_counter_is_per_ip_and_succeed_refunds_only_that_key(monkeypatch):
    monkeypatch.setattr(auth, "LOGIN_MAX_ATTEMPTS", 2)
    limiter = auth.LoginLimiter(clock=lambda: 1000.0)
    attacker = [limiter.attempt("admin@ateneo.cu", "198.51.100.1") for _ in range(5)]
    assert attacker[:2] == [0, 0] and all(attacker[2:])
    assert limiter.attempt("admin@ateneo.cu", "203.0.113.7") == 0  # el admin real no se ve
    limiter.succeed("admin@ateneo.cu", "203.0.113.7")
    assert "email:admin@ateneo.cu|203.0.113.7" not in limiter.failures
    assert limiter.failures["ip:203.0.113.7"][1] == 0  # el login correcto no gasta intentos
    assert "email:admin@ateneo.cu|198.51.100.1" in limiter.failures
