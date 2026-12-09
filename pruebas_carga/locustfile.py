"""Prueba de carga y estrés del SGR con Locust.

Cada usuario simulado entra con un rol (Profesional, Delegado o Coordinador) y recorre sus pantallas principales.
Credenciales por variables de entorno, nunca en el código:
  SGR_USUARIO_PROFESIONAL / SGR_CLAVE_PROFESIONAL (y lo mismo para DELEGADO y COORDINADOR), o
  SGR_SESIONES="Profesional=<sessionid>;Delegado=<sessionid>;Coordinador=<sessionid>" con sesiones ya iniciadas.

Ejemplo:
  locust -f pruebas_carga/locustfile.py --host https://34-238-129-191.sslip.io --headless -u 50 -r 5 -t 2m --csv resultados/carga
"""
import os
import re

from locust import HttpUser, between, task

SESIONES = dict(p.split('=', 1) for p in os.environ.get('SGR_SESIONES', '').split(';') if '=' in p)


class UsuarioSGR(HttpUser):
    abstract = True
    rol = ''
    wait_time = between(1, 4)

    def on_start(self):
        if self.rol in SESIONES:
            self.client.cookies.set('sessionid', SESIONES[self.rol])
            return
        usuario = os.environ.get(f'SGR_USUARIO_{self.rol.upper()}')
        clave = os.environ.get(f'SGR_CLAVE_{self.rol.upper()}')
        if not usuario or not clave:
            raise RuntimeError(f'Faltan credenciales para el rol {self.rol}')
        pagina = self.client.get('/usuarios/login/', name='Login (formulario)')
        token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', pagina.text)
        with self.client.post('/usuarios/login/', name='Login (envío)', catch_response=True,
                              data={'username': usuario, 'password': clave, 'csrfmiddlewaretoken': token.group(1) if token else ''},
                              headers={'Referer': self.host + '/usuarios/login/'}) as r:
            if 'cambiar-clave' in r.url:
                r.failure(f'{self.rol}: el usuario debe cambiar su clave inicial antes de la prueba')
            elif 'incorrectos' in r.text:
                r.failure(f'{self.rol}: usuario o clave incorrectos')
            elif 'desactivada' in r.text:
                r.failure(f'{self.rol}: cuenta desactivada')
            elif r.url.rstrip('/').endswith('/usuarios/login'):
                r.failure(f'{self.rol}: no se inició sesión (HTTP {r.status_code})')

    def ver(self, ruta, nombre):
        with self.client.get(ruta, name=nombre, catch_response=True, allow_redirects=False) as r:
            if r.status_code != 200:
                r.failure(f"HTTP {r.status_code} hacia {r.headers.get('Location', '')}")


class Visitante(HttpUser):
    """Sin sesión: login, archivos estáticos y documentación de la API."""
    weight = 1
    wait_time = between(1, 3)

    @task(3)
    def login(self):
        self.client.get('/usuarios/login/', name='Visitante: login')

    @task(2)
    def estaticos(self):
        self.client.get('/static/css/estilos.css', name='Visitante: CSS')

    @task(1)
    def esquema_api(self):
        with self.client.get('/api/schema/', name='Visitante: esquema API', catch_response=True) as r:
            if r.status_code == 429:
                r.success()


class Profesional(UsuarioSGR):
    rol = 'Profesional'
    weight = 6

    @task(4)
    def panel(self):
        self.ver('/actividades/dashboard_profesional/', 'Profesional: panel')

    @task(2)
    def actividades(self):
        self.ver('/actividades/listar/', 'Profesional: mis actividades')

    @task(1)
    def alertas(self):
        self.ver('/monitoreo/alertas/', 'Profesional: alertas')


class Delegado(UsuarioSGR):
    rol = 'Delegado'
    weight = 2

    @task(3)
    def panel(self):
        self.ver('/monitoreo/delegado/dashboard/', 'Delegado: panel')

    @task(2)
    def tubo(self):
        self.ver('/monitoreo/tubo-equipo/', 'Delegado: Tubo de compromisos')


class Coordinador(UsuarioSGR):
    rol = 'Coordinador'
    weight = 2

    @task(2)
    def panel(self):
        self.ver('/tubo/dashboard/', 'Coordinador: panel')

    @task(2)
    def metas(self):
        self.ver('/monitoreo/metas/tablero/', 'Coordinador: tablero de metas')

    @task(1)
    def indicadores(self):
        self.ver('/monitoreo/indicadores/tablero/', 'Coordinador: tablero de indicadores')

    @task(1)
    def actividades(self):
        self.ver('/tubo/actividades-globales/', 'Coordinador: actividades globales')
