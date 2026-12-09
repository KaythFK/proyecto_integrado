"""Base de las pruebas Selenium: navegador Chrome, inicio de sesión, capturas y reporte de resultados."""
import os
import shutil
import sys
import tempfile
import time
import traceback
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import override_settings
from selenium import webdriver
from selenium.common.exceptions import ElementClickInterceptedException, StaleElementReferenceException
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait

from .datos import CLAVE, preparar

NAVEGADOR = os.environ.get('SELENIUM_NAVEGADOR', 'chrome').lower()
NOMBRES = {'chrome': 'Chrome', 'edge': 'Edge'}
MOVIL = os.environ.get('SELENIUM_MOVIL') == '1'
CARPETA = (Path(__file__).resolve().parent / 'resultados' / ('' if NAVEGADOR == 'chrome' else NAVEGADOR)
           / ('movil' if MOVIL else ''))
RESULTADOS = []


def escribir(texto):
    codificacion = sys.stdout.encoding or 'utf-8'
    sys.stdout.write(texto.encode(codificacion, 'replace').decode(codificacion) + '\n')


@override_settings(DEBUG=False)
class PruebaSelenium(StaticLiveServerTestCase):
    host = '127.0.0.1'

    @classmethod
    def setUpClass(cls):
        cls._media = tempfile.mkdtemp()
        cls._ajuste_media = override_settings(MEDIA_ROOT=cls._media, SECURE_SSL_REDIRECT=False,
                                              SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False)
        cls._ajuste_media.enable()
        super().setUpClass()
        if NAVEGADOR not in NOMBRES:
            raise ValueError(f'SELENIUM_NAVEGADOR debe ser chrome o edge, no {NAVEGADOR}.')
        opciones = webdriver.EdgeOptions() if NAVEGADOR == 'edge' else webdriver.ChromeOptions()
        if os.environ.get('SELENIUM_VISIBLE') != '1':
            opciones.add_argument('--headless=new')
        if MOVIL:
            opciones.add_experimental_option('mobileEmulation', {
                'deviceMetrics': {'width': 390, 'height': 844, 'pixelRatio': 3, 'touch': True},
                'userAgent': 'Mozilla/5.0 (Linux; Android 14; Pixel 7) AppleWebKit/537.36 '
                             '(KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36'})
        else:
            opciones.add_argument('--window-size=1366,900')
        opciones.add_argument('--lang=es-CL')
        cls.navegador = webdriver.Edge(options=opciones) if NAVEGADOR == 'edge' else webdriver.Chrome(options=opciones)
        cls.navegador.implicitly_wait(0)
        (CARPETA / 'capturas').mkdir(parents=True, exist_ok=True)

    @classmethod
    def tearDownClass(cls):
        cls.navegador.quit()
        super().tearDownClass()
        cls._ajuste_media.disable()
        shutil.rmtree(cls._media, ignore_errors=True)
        escribir_reporte()

    def setUp(self):
        self.d = preparar()
        self.navegador.delete_all_cookies()

    def ir(self, ruta):
        self.navegador.get(self.live_server_url + ruta)

    def esperar(self, css, visible=True, segundos=10):
        condicion = EC.visibility_of_element_located if visible else EC.presence_of_element_located
        return WebDriverWait(self.navegador, segundos).until(condicion((By.CSS_SELECTOR, css)))

    def esperar_invisible(self, css, segundos=10):
        WebDriverWait(self.navegador, segundos).until(EC.invisibility_of_element_located((By.CSS_SELECTOR, css)))

    def esperar_url(self, fragmento, segundos=10):
        WebDriverWait(self.navegador, segundos).until(EC.url_contains(fragmento))

    def esperar_salida_de(self, fragmento, segundos=10):
        WebDriverWait(self.navegador, segundos).until(lambda n: fragmento not in n.current_url)

    def esperar_texto(self, texto, segundos=10):
        WebDriverWait(self.navegador, segundos, ignored_exceptions=[StaleElementReferenceException]).until(
            lambda n: texto in n.find_element(By.TAG_NAME, 'body').text)

    def elemento(self, css):
        return self.navegador.find_element(By.CSS_SELECTOR, css)

    def escribir_en(self, css, texto):
        campo = self.elemento(css)
        campo.clear()
        campo.send_keys(texto)

    def fijar(self, css, valor):
        """Asigna el valor directamente (campos de fecha, cuyo formato depende del idioma del navegador)."""
        self.navegador.execute_script(
            "const c = document.querySelector(arguments[0]); c.value = arguments[1];"
            "c.dispatchEvent(new Event('change', {bubbles: true}));", css, valor)

    def elegir(self, css, valor=None, texto=None):
        lista = Select(self.elemento(css))
        if valor is not None:
            lista.select_by_value(str(valor))
        else:
            lista.select_by_visible_text(texto)

    def clic(self, css):
        for intento in range(3):
            boton = self.esperar(css)
            try:
                self.navegador.execute_script("arguments[0].scrollIntoView({block: 'center', behavior: 'instant'});", boton)
                try:
                    boton.click()
                except ElementClickInterceptedException:
                    self.navegador.execute_script('arguments[0].click();', boton)
                return
            except StaleElementReferenceException:
                if intento == 2:
                    raise

    def enviar_formulario(self):
        self.clic('form[method="POST"] button[type="submit"]')

    def texto(self):
        return self.elemento('body').text

    def iniciar_sesion(self, correo, clave=CLAVE):
        self.ir('/usuarios/login/')
        self.escribir_en('#username', correo)
        self.escribir_en('#password', clave)
        self.clic('#btnEntrar')

    def entrar_como(self, rol):
        self.iniciar_sesion(self.d[rol].correo)
        WebDriverWait(self.navegador, 10).until(lambda n: '/usuarios/login' not in n.current_url)

    def capturar(self, nombre):
        ruta = CARPETA / 'capturas' / f'{nombre}.png'
        if MOVIL:
            self.navegador.execute_script(
                "if (!document.querySelector('.modal.show')) document.querySelector('main')?.scrollIntoView({behavior: 'instant'});")
        self.navegador.save_screenshot(str(ruta))
        return ruta.name

    def capturar_ahora(self):
        """Toma la captura del caso en este punto, en vez de al final."""
        self.captura_tomada = self.capturar(self.codigo_caso)

    @contextmanager
    def caso(self, codigo, descripcion, esperado):
        escribir(f'\n{codigo} {descripcion}')
        self.codigo_caso, self.captura_tomada = codigo, None
        inicio = time.time()
        try:
            yield
        except Exception as error:
            captura = self.capturar(f'{codigo}_falla')
            detalle = str(error).strip().splitlines()[0] if str(error).strip() else type(error).__name__
            RESULTADOS.append((codigo, descripcion, esperado, 'FALLA', detalle, captura, time.time() - inicio))
            escribir(f'  FALLA  {detalle}')
            escribir(traceback.format_exc(limit=3))
            raise
        captura = self.captura_tomada or self.capturar(codigo)
        RESULTADOS.append((codigo, descripcion, esperado, 'APROBADO', '', captura, time.time() - inicio))
        escribir(f'  OK     ({time.time() - inicio:.1f} s)')


def escribir_reporte():
    if not RESULTADOS:
        return
    filas = sorted(RESULTADOS)
    aprobados = sum(1 for f in filas if f[3] == 'APROBADO')
    lineas = [
        '# Resultados de las pruebas Selenium',
        '',
        f"Ejecución: {datetime.now():%d-%m-%Y %H:%M} · Navegador: {NOMBRES[NAVEGADOR]}{' (vista móvil 390x844)' if MOVIL else ''} · Casos: {len(filas)} · "
        f"Aprobados: {aprobados} · Fallidos: {len(filas) - aprobados}",
        '',
        '| ID | Caso | Resultado esperado | Resultado | Detalle | Tiempo | Captura |',
        '|---|---|---|---|---|---|---|',
    ]
    for codigo, descripcion, esperado, resultado, detalle, captura, segundos in filas:
        lineas.append(f'| {codigo} | {descripcion} | {esperado} | {resultado} | {detalle.replace("|", "/")} | '
                      f'{segundos:.1f} s | [ver](capturas/{captura}) |')
    (CARPETA / 'reporte.md').write_text('\n'.join(lineas) + '\n', encoding='utf-8')
    escribir(f'\nResultado Selenium: {aprobados}/{len(filas)} casos aprobados. Reporte: {CARPETA / "reporte.md"}')
