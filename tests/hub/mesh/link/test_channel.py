"""Use only Lux private trust material and the TLS 1.3 wire version."""

import ssl
from pathlib import Path

from punt_lux.trust import CertificateAuthority
from tests.hub.mesh.link.test_mesh import _node


def test_tls_context(tmp_path: Path) -> None:
    ca = CertificateAuthority.create()
    (tmp_path / "ca").write_bytes(ca.certificate_pem())
    peer, material = _node(tmp_path, ca, "a")
    for dial in (True, False):
        context, _ = material.load(peer, outbound=dial)
        assert (
            context.minimum_version == context.maximum_version == ssl.TLSVersion.TLSv1_3
        )
        assert context.verify_mode == ssl.CERT_REQUIRED
        assert context.check_hostname == dial
        assert not context.hostname_checks_common_name
        assert context.get_ca_certs(binary_form=True) == [
            ssl.PEM_cert_to_DER_cert(ca.certificate_pem().decode())
        ]
