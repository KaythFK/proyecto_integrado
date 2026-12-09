"""Pruebas de seguridad externas del SGR, alineadas con OWASP Top 10 (2021).

Se ejecutan desde fuera del servidor, sin credenciales reales, y solo leen.
Uso: python pruebas_seguridad/revisar_seguridad.py https://34-238-129-191.sslip.io
"""
import socket
import warnings
import ssl
import sys
from urllib.parse import urlparse

import requests

warnings.filterwarnings("ignore", category=DeprecationWarning)
BASE = (sys.argv[1] if len(sys.argv) > 1 else 'https://34-238-129-191.sslip.io').rstrip('/')
HOST = urlparse(BASE).hostname
resultados = []


def verificar(owasp, nombre, ok, detalle=''):
    resultados.append((owasp, nombre, ok, detalle))
    print(f"{'OK   ' if ok else 'FALLA'} [{owasp}] {nombre}{' - ' + detalle if detalle else ''}")


def get(ruta, **kw):
    return requests.get(BASE + ruta, allow_redirects=False, timeout=20, **kw)


protegidas = ['/actividades/dashboard_profesional/', '/actividades/listar/', '/monitoreo/delegado/dashboard/',
              '/monitoreo/metas/tablero/', '/tubo/', '/tubo/dashboard/', '/administracion/dashboard_admin/',
              '/administracion/vecinos/', '/usuarios/roles/', '/comunidad/organizaciones/', '/actividades/evidencias/']
for ruta in protegidas:
    r = get(ruta)
    verificar('A01', f'Sin sesión, {ruta} redirige al login', r.status_code in (301, 302) and '/usuarios/login' in r.headers.get('Location', ''), f'HTTP {r.status_code}')

r = get('/media/evidencias/prueba.jpg')
verificar('A01', 'Archivos subidos no se sirven sin sesión', r.status_code in (302, 403, 404), f'HTTP {r.status_code}')
r = get('/api/compromisos/')
verificar('A01', 'API sin token responde 401', r.status_code == 401, f'HTTP {r.status_code}')
r = get('/api/perfil/', headers={'Authorization': 'Bearer token.falso.123'})
verificar('A01', 'API con token falso responde 401', r.status_code == 401, f'HTTP {r.status_code}')

r = requests.get(f'http://{HOST}/usuarios/login/', allow_redirects=False, timeout=20)
verificar('A02', 'HTTP redirige a HTTPS', r.status_code in (301, 302, 308) and r.headers.get('Location', '').startswith('https://'), f'HTTP {r.status_code}')
r = get('/usuarios/login/')
hsts = r.headers.get('Strict-Transport-Security', '')
verificar('A02', 'Cabecera HSTS presente', 'max-age=' in hsts, hsts)
cookie = r.headers.get('Set-Cookie', '')
verificar('A02', 'Cookie CSRF marcada Secure', 'csrftoken' in cookie and 'Secure' in cookie)
contexto = ssl.create_default_context()
with socket.create_connection((HOST, 443), timeout=20) as s, contexto.wrap_socket(s, server_hostname=HOST) as t:
    version = t.version()
    certificado = t.getpeercert()
verificar('A02', 'TLS 1.2 o superior con certificado válido', version in ('TLSv1.2', 'TLSv1.3'), f"{version}, vence {certificado.get('notAfter')}")
try:
    viejo = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    viejo.check_hostname = False
    viejo.verify_mode = ssl.CERT_NONE
    viejo.maximum_version = ssl.TLSVersion.TLSv1_1
    with socket.create_connection((HOST, 443), timeout=20) as s, viejo.wrap_socket(s, server_hostname=HOST):
        acepta_viejo = True
except (ssl.SSLError, OSError):
    acepta_viejo = False
verificar('A02', 'Rechaza TLS 1.0/1.1', not acepta_viejo)

for carga in ["' OR '1'='1", 'admin"--', '<script>alert(1)</script>']:
    r = requests.post(BASE + '/api/token/', json={'username': carga, 'password': carga}, timeout=20)
    verificar('A03', f'API de login resiste la entrada {carga!r}', r.status_code in (400, 401), f'HTTP {r.status_code}')
r = get('/usuarios/login/', params={'next': '<script>alert(1)</script>'})
verificar('A03', 'El login no refleja scripts del parámetro next', '<script>alert(1)</script>' not in r.text)

verificar('A05', 'X-Frame-Options DENY', r.headers.get('X-Frame-Options') == 'DENY', r.headers.get('X-Frame-Options', ''))
verificar('A05', 'X-Content-Type-Options nosniff', r.headers.get('X-Content-Type-Options') == 'nosniff')
verificar('A05', 'Referrer-Policy definida', bool(r.headers.get('Referrer-Policy')), r.headers.get('Referrer-Policy', ''))
r = get('/ruta-que-no-existe-xyz/')
verificar('A05', 'Modo DEBUG desactivado (404 sin detalles)', r.status_code == 404 and 'Traceback' not in r.text and 'URLconf' not in r.text, f'HTTP {r.status_code}')
for ruta in ['/.env', '/.git/config', '/requirements.txt', '/manage.py', '/phpMyAdmin/setup/', '/static/../config/settings.py']:
    r = get(ruta)
    verificar('A05', f'No expone {ruta}', r.status_code in (301, 302, 403, 404), f'HTTP {r.status_code}')
for puerto in (3306, 8080):
    try:
        socket.create_connection((HOST, puerto), timeout=5).close()
        abierto = True
    except OSError:
        abierto = False
    verificar('A05', f'Puerto {puerto} cerrado desde internet', not abierto)

r = requests.post(BASE + '/api/token/', json={'username': 'no.existe@correo.cl', 'password': 'Incorrecta123'}, timeout=20)
verificar('A07', 'Login con usuario inexistente se rechaza', r.status_code == 401, f'HTTP {r.status_code}')

total = len(resultados)
correctas = sum(1 for *_, ok, _ in resultados if ok)
print(f'\nResultado: {correctas}/{total} controles correctos')
sys.exit(0 if correctas == total else 1)
