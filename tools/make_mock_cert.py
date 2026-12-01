"""生成本机反代用的自签 TLS 证书（tools/_mock_tls_cert.pem / _mock_tls_key.pem）。

SAN 含 127.0.0.1 与 localhost，有效期 10 年。天气 App 的域名被改成
https://127.0.0.1:8899/ 之后要做 TLS 握手，用自签证书即可。

用法：python tools/make_mock_cert.py   （需要 cryptography）
"""
from cryptography.x509.oid import NameOID
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa

HERE = os.path.dirname(os.path.abspath(__file__))
key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "127.0.0.1")])
now = dt.datetime.now(dt.timezone.utc)
cert = (x509.CertificateBuilder()
        .subject_name(name).issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(days=1))
        .not_valid_after(now + dt.timedelta(days=3650))
        .add_extension(x509.SubjectAlternativeName([
            x509.DNSName("localhost"),
            x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
        ]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256()))
open(os.path.join(HERE, "_mock_tls_key.pem"), "wb").write(
    key.private_bytes(serialization.Encoding.PEM,
                      serialization.PrivateFormat.TraditionalOpenSSL,
                      serialization.NoEncryption()))
open(os.path.join(HERE, "_mock_tls_cert.pem"), "wb").write(
    cert.public_bytes(serialization.Encoding.PEM))
print("cert written")