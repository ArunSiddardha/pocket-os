"""Private certificate authority and server certificate.

The reader's TLS library only compares DNS names, so the IP address is listed as a DNS name as well as an IP."""
import datetime as dt
import ipaddress
import os

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from . import config

# Backdated so a reader whose clock is a little behind still accepts it.
START = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)
NAME = "pocketos-bridge"


def _write(path, data: bytes, mode: int) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def _key_pem(key) -> bytes:
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption())


def ensure_ca():
    config.ensure_data()
    crt, key = config.DATA / "ca.pem", config.DATA / "ca.key"
    if crt.exists() and key.exists():
        return (x509.load_pem_x509_certificate(crt.read_bytes()),
                serialization.load_pem_private_key(key.read_bytes(), None))
    k = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Pocket OS private CA")])
    c = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(k.public_key())
         .serial_number(x509.random_serial_number()).not_valid_before(START)
         .not_valid_after(START + dt.timedelta(days=3650))
         .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
         .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
         .add_extension(x509.SubjectKeyIdentifier.from_public_key(k.public_key()), critical=False)
         .sign(k, hashes.SHA256()))
    _write(key, _key_pem(k), 0o600)
    _write(crt, c.public_bytes(serialization.Encoding.PEM), 0o644)
    return c, k


def ensure_server(host: str, stem: str = "server"):
    """Server certificate for this address or name. Reissued when it changes or nears expiry."""
    ca, ca_key = ensure_ca()
    crt, key = config.DATA / f"{stem}.pem", config.DATA / f"{stem}.key"
    now = dt.datetime.now(dt.timezone.utc)
    if crt.exists() and key.exists():
        c = x509.load_pem_x509_certificate(crt.read_bytes())
        names = c.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        if (host in names.get_values_for_type(x509.DNSName) and c.issuer == ca.subject
                and c.not_valid_after_utc - now > dt.timedelta(days=30)):
            return crt, key
    k = ec.generate_private_key(ec.SECP256R1())
    san = [x509.DNSName(host), x509.DNSName(NAME)]
    try:
        san.append(x509.IPAddress(ipaddress.ip_address(host)))
    except ValueError:
        pass        # a name
    c = (x509.CertificateBuilder()
         .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, NAME)])).issuer_name(ca.subject)
         .public_key(k.public_key()).serial_number(x509.random_serial_number()).not_valid_before(START)
         .not_valid_after(min(now + dt.timedelta(days=800), ca.not_valid_after_utc))
         .add_extension(x509.SubjectAlternativeName(san), critical=False)
         .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
         .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
         .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
         .sign(ca_key, hashes.SHA256()))
    _write(key, _key_pem(k), 0o600)
    _write(crt, c.public_bytes(serialization.Encoding.PEM), 0o644)
    return crt, key
