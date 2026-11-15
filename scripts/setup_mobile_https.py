"""Persistent project CA and SAN certificate for local mobile access."""
import argparse
import ipaddress
import json
import socket
from datetime import datetime,timedelta,timezone
from pathlib import Path
from cryptography import x509
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID,ExtendedKeyUsageOID

ROOT=Path(__file__).resolve().parents[1]/'hardware/.tls'


def save_key(path,key):
    path.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))


def setup(addresses):
    ROOT.mkdir(parents=True,exist_ok=True)
    now=datetime.now(timezone.utc)
    key_path,ca_path=ROOT/'root-ca.key',ROOT/'root-ca.pem'
    if key_path.exists()!=ca_path.exists():raise RuntimeError('根证书与私钥不完整，请从备份恢复，不自动覆盖信任根。')
    if key_path.exists():
        ca_key=serialization.load_pem_private_key(key_path.read_bytes(),None)
        ca=x509.load_pem_x509_certificate(ca_path.read_bytes())
    else:
        ca_key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'Zhishiku Local Mobile CA')])
        ca=(x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(ca_key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(days=1)).not_valid_after(now+timedelta(days=3650)).add_extension(x509.BasicConstraints(ca=True,path_length=0),critical=True).add_extension(x509.KeyUsage(digital_signature=True,content_commitment=False,key_encipherment=False,data_encipherment=False,key_agreement=False,key_cert_sign=True,crl_sign=True,encipher_only=False,decipher_only=False),critical=True).sign(ca_key,hashes.SHA256()))
        save_key(key_path,ca_key);ca_path.write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    (ROOT/'root-ca.cer').write_bytes(ca.public_bytes(serialization.Encoding.DER))
    addresses=sorted(set(addresses+['127.0.0.1','::1']))
    manifest=ROOT/'addresses.json';leaf=ROOT/'server.pem';leaf_key=ROOT/'server.key'
    if leaf.exists() and leaf_key.exists() and manifest.exists():
        existing=x509.load_pem_x509_certificate(leaf.read_bytes())
        if json.loads(manifest.read_text())==addresses and existing.not_valid_after_utc>now+timedelta(days=30):return
    key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    cert=(x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'Zhishiku Mobile')])).issuer_name(ca.subject).public_key(key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(days=1)).not_valid_after(now+timedelta(days=397)).add_extension(x509.SubjectAlternativeName([x509.DNSName('localhost'),x509.DNSName(socket.gethostname())]+[x509.IPAddress(ipaddress.ip_address(a)) for a in addresses]),critical=False).add_extension(x509.BasicConstraints(ca=False,path_length=None),critical=True).add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),critical=False).add_extension(x509.KeyUsage(digital_signature=True,content_commitment=False,key_encipherment=True,data_encipherment=False,key_agreement=False,key_cert_sign=False,crl_sign=False,encipher_only=False,decipher_only=False),critical=True).sign(ca_key,hashes.SHA256()))
    save_key(leaf_key,key);leaf.write_bytes(cert.public_bytes(serialization.Encoding.PEM));manifest.write_text(json.dumps(addresses))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('addresses',nargs='*');args=parser.parse_args();setup(args.addresses);print('Local HTTPS certificate ready; private keys remain in hardware/.tls')
