"""
Self-signed HTTPS certificate for the anchor
A phone browser only allow michrophone access on HTTPS pages.
A self-signed certificate gives us HTTPS on the room Wi-Fi. 
The phone shows a warning once ("this connection is not private").
"""

import datetime
import ipaddress
import socket
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

CERT_DIR = Path(__file__).resolve().parent.parent / ".certs"

def lan_ip(): 
    '''
    Return the MAC IP address on the local WiFi network. 
    This IP address is used to reach the anchor.
    '''
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()

#helping function
def generate_self_signed_cert(ip: str, cert_file: Path, key_file: Path):
    """Create a self-signed certificate for this IP and write it to the two files."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "RoomOS anchor")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=365))
        .add_extension(
            x509.SubjectAlternativeName(
                [
                    x509.DNSName("localhost"),
                    x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
                    x509.IPAddress(ipaddress.ip_address(ip)),
                ]
            ),
            critical=False,
        )
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False
        )
        .sign(key, hashes.SHA256())
    )
    cert_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_file.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.TraditionalOpenSSL,
            serialization.NoEncryption(),
        )
    )



def ensure_certificates(ip):
    """
    Return (cert_file, key_file), creating them if needed for this IP.
    """
    CERT_DIR.mkdir(parents=True, exist_ok=True)
    cert_file = CERT_DIR / f"anchor_cert_{ip}.pem"
    key_file = CERT_DIR / f"anchor_key_{ip}.pem"

    if not cert_file.exists() or not key_file.exists():
        generate_self_signed_cert(ip, cert_file, key_file)

    return cert_file, key_file
