"""局域网访问:本机地址、自签名证书、二维码。手机浏览器只允许 HTTPS 页面使用麦克风。"""
import io, re, socket, ssl, subprocess
from pathlib import Path

CERT = Path(__file__).parent / ".cert"


def address():
    """本机的局域网 IP，优先真实网卡(避开 VPN);没有联网返回 None。"""
    for i in range(10):
        ip = subprocess.run(["ipconfig", "getifaddr", f"en{i}"], capture_output=True, text=True).stdout.strip()
        if ip and not ip.startswith("169.254."):
            return ip
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))  # UDP connect 只查路由，不发送数据
            ip = s.getsockname()[0]
        except OSError:
            return None
    return None if ip.startswith("127.") else ip


def context(ip):
    """证书只含本机 IP，私钥只存在本机;换了网络或快过期时重新生成。"""
    crt, key, tag = CERT / "cert.pem", CERT / "key.pem", CERT / "ip"
    fresh = crt.exists() and key.exists() and tag.exists() and tag.read_text() == ip and subprocess.run(
        ["openssl", "x509", "-in", str(crt), "-noout", "-checkend", "604800"], capture_output=True).returncode == 0
    if not fresh:
        CERT.mkdir(mode=0o700, exist_ok=True)
        conf = CERT / "openssl.cnf"
        conf.write_text(f"[req]\ndistinguished_name=dn\nx509_extensions=v3\nprompt=no\n[dn]\nCN=Spoken English {ip}\n[v3]\nsubjectAltName=IP:{ip}\n"
                        "basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\n")
        r = subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-sha256", "-days", "365", "-config", str(conf),
                            "-keyout", str(key), "-out", str(crt)], capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError("证书生成失败:" + r.stderr[-300:])
        key.chmod(0o600)
        tag.write_text(ip)
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    c.load_cert_chain(crt, key)
    return c


def qr_svg(url):
    import segno
    b = io.BytesIO()
    segno.make(url, error="m").save(b, kind="svg", omitsize=True, border=3, light="#fff", xmldecl=False)
    return re.sub(r"\s*\n\s*", "", b.getvalue().decode())
