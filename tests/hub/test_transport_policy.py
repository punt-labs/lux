"""Tests for punt_lux.hub.transport_policy -- luxd loopback trust policy."""

from __future__ import annotations

from punt_lux.hub.transport_policy import LoopbackTransportPolicy


class TestAllowsBindHost:
    def test_loopback_hosts_are_allowed(self):
        policy = LoopbackTransportPolicy()
        assert policy.allows_bind_host("127.0.0.1") is True
        assert policy.allows_bind_host("localhost") is True

    def test_ipv6_loopback_is_not_a_bind_host(self):
        """Clients dial 127.0.0.1, so an IPv6-only bind would be unreachable."""
        assert LoopbackTransportPolicy().allows_bind_host("::1") is False
        assert LoopbackTransportPolicy().allows_bind_host("[::1]") is False

    def test_ipv6_loopback_host_header_is_still_allowed(self):
        assert LoopbackTransportPolicy().allows_host_header("[::1]:8430") is True

    def test_bracketed_ipv4_host_header_is_refused(self):
        policy = LoopbackTransportPolicy()
        assert policy.allows_host_header("[127.0.0.1]") is False
        assert policy.allows_host_header("[127.0.0.1]:8430") is False

    def test_bracketed_ipv4_origin_is_refused(self):
        assert (
            LoopbackTransportPolicy().allows_origin_header("http://[127.0.0.1]")
            is False
        )

    def test_off_loopback_bind_is_refused(self):
        """A routable interface is the off-loopback case luxd refuses at startup."""
        assert LoopbackTransportPolicy().allows_bind_host("192.0.2.1") is False

    def test_another_foreign_host_is_refused(self):
        assert LoopbackTransportPolicy().allows_bind_host("192.168.1.10") is False

    def test_custom_hostnames_replace_the_default_allowlist(self):
        policy = LoopbackTransportPolicy(hostnames=("example.test",))
        assert policy.allows_bind_host("example.test") is True
        assert policy.allows_bind_host("127.0.0.1") is False


class TestSecuritySettings:
    def test_dns_rebinding_protection_enabled(self):
        settings = LoopbackTransportPolicy().security_settings()
        assert settings.enable_dns_rebinding_protection

    def test_allowed_hosts_are_loopback_with_wildcard_port(self):
        hosts = LoopbackTransportPolicy().security_settings().allowed_hosts
        assert hosts == ["127.0.0.1:*", "localhost:*", "[::1]:*"]

    def test_allowed_origins_mirror_the_allowlist_across_schemes_and_ports(self):
        origins = LoopbackTransportPolicy().security_settings().allowed_origins
        assert "http://localhost" in origins
        assert "http://localhost:*" in origins
        assert "https://127.0.0.1:*" in origins
        # A foreign host is never present.
        assert not any("evil" in origin for origin in origins)
