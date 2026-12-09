"""Pruebas funcionales automatizadas de la interfaz web del SGR con Selenium (casos SEL-01 a SEL-14).

Ejecución: python manage.py test pruebas_selenium
Con el navegador visible: $env:SELENIUM_VISIBLE = '1' antes de ejecutar.
En Microsoft Edge: $env:SELENIUM_NAVEGADOR = 'edge' (los resultados quedan en resultados/edge/).
"""
import io
from datetime import date

from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from actividadApp.models import Actividad, Evidencia, Retroalimentacion
from monitoreoApp.models import Indicador, Meta

from .base import MOVIL, PruebaSelenium
from .datos import evidencia_pendiente


def imagen_en_disco(carpeta, nombre='evidencia.png', color='red'):
    ruta = f'{carpeta}/{nombre}'
    Image.new('RGB', (320, 240), color).save(ruta)
    return ruta


class FlujosSGR(PruebaSelenium):

    def test_sel01_login_valido(self):
        with self.caso('SEL-01', 'Inicio de sesión con credenciales válidas',
                       'Cada rol entra a su panel'):
            destinos = {'profesional': '/actividades/dashboard_profesional/', 'delegado': '/monitoreo/delegado/dashboard/',
                        'coordinador': '/tubo/dashboard/', 'administrador': '/administracion/dashboard_admin/'}
            for rol, ruta in destinos.items():
                self.navegador.delete_all_cookies()
                self.iniciar_sesion(self.d[rol].correo)
                self.esperar_url(ruta)
            self.esperar_texto('Bienvenid')

    def test_sel02_login_invalido(self):
        with self.caso('SEL-02', 'Inicio de sesión con credenciales inválidas',
                       'Mensaje de error y permanece en el login'):
            self.iniciar_sesion(self.d['profesional'].correo, 'ClaveIncorrecta.123')
            self.esperar_texto('Usuario o contraseña incorrectos')
            self.assertIn('/usuarios/login', self.navegador.current_url)

    def test_sel03_acceso_otro_rol(self):
        with self.caso('SEL-03', 'Profesional intenta entrar a una pantalla del Administrador',
                       'Se cierra la sesión y se informa la falta de permisos'):
            self.entrar_como('profesional')
            self.ir('/administracion/dashboard_admin/')
            self.esperar_url('/usuarios/login')
            self.esperar_texto('No tienes permisos')
            self.capturar_ahora()
            self.ir('/actividades/dashboard_profesional/')
            self.esperar_url('/usuarios/login')

    def test_sel04_cambio_periodo(self):
        with self.caso('SEL-04', 'Cambio de período en el panel del Profesional',
                       'Muestra el período elegido y lo mantiene al navegar'):
            self.entrar_como('profesional')
            self.esperar_texto('Período vigente')
            self.clic('button.dropdown-toggle[data-bs-toggle="dropdown"]')
            self.clic(f'a.dropdown-item[href="?periodo={self.d["vencido"].pk}"]')
            self.esperar_texto('El período Período vencido está vencido')
            self.ir('/actividades/listar/')
            self.ir('/actividades/dashboard_profesional/')
            self.esperar_texto('El período Período vencido está vencido')

    def test_sel05_registrar_actividad(self):
        with self.caso('SEL-05', 'Registro de una nueva actividad',
                       'La actividad se guarda y aparece en Mis actividades'):
            self.entrar_como('profesional')
            self.ir('/actividades/profesional/actividad/registrar/')
            self.fijar('#id_fecha_finalizacion', date.today().isoformat())
            self.escribir_en('#id_solicitud_problema', 'Vecina solicita poda de árbol en pasaje')
            self.escribir_en('#id_accion', 'Se coordinó la poda con la cuadrilla municipal')
            self.elegir('#id_estado_progreso', 'FINALIZADA')
            self.elegir('#id_id_meta', self.d['meta'].pk)
            self.enviar_formulario()
            self.esperar_texto('Actividad registrada')
            nueva = Actividad.objects.get(solicitud_problema='Vecina solicita poda de árbol en pasaje')
            self.ir('/actividades/listar/')
            self.esperar_texto(nueva.codigo_unico)

    def test_sel06_actividad_periodo_vencido(self):
        with self.caso('SEL-06', 'Nueva actividad con el período vencido elegido en el panel',
                       'Ventana "Registro no disponible" y formulario deshabilitado'):
            self.entrar_como('profesional')
            self.ir(f'/actividades/dashboard_profesional/?periodo={self.d["vencido"].pk}')
            self.clic(f'a.btn[href$="/actividades/profesional/actividad/registrar/?periodo={self.d["vencido"].pk}"]')
            self.esperar('#modalBloqueo')
            self.assertIn('Registro no disponible', self.elemento('#tituloBloqueo').text)
            self.assertFalse(self.elemento('#id_solicitud_problema').is_enabled())

    def test_sel07_subir_evidencias(self):
        with self.caso('SEL-07', 'Subida de evidencias con revisión previa',
                       'Vista previa, ver en grande, confirmación y evidencias pendientes'):
            self.entrar_como('profesional')
            self.ir(f'/actividades/profesional/evidencia/registrar/{self.d["actividad"].pk}/')
            foto = imagen_en_disco(self._media, 'foto_terreno.png')
            self.elemento('input[type="file"][name="archivo_foto"]').send_keys(foto)
            self.esperar('#listaArchivos button[title="Ver en grande"]')
            self.clic('#listaArchivos button[title="Ver en grande"]')
            self.esperar('#modalImagen #imagenGrande')
            self.assertEqual(self.elemento('#tituloImagen').text, 'foto_terreno.png')
            self.clic('#modalImagen .btn-close')
            self.esperar_invisible('#modalImagen')
            self.clic('#btnGuardar')
            self.esperar('#modalConfirmar')
            self.assertIn('foto_terreno.png', self.elemento('#resumenConfirmar').text)
            self.clic('#btnConfirmar')
            self.esperar_url('/actividades/dashboard_profesional/')
            evidencia = Evidencia.objects.get(id_actividad=self.d['actividad'])
            self.assertEqual(evidencia.estado_revision, 'PENDIENTE')

    def test_sel08_formato_no_permitido(self):
        with self.caso('SEL-08', 'Evidencia con formato no permitido',
                       'Aviso inmediato y el archivo no se adjunta'):
            self.entrar_como('profesional')
            self.ir(f'/actividades/profesional/evidencia/registrar/{self.d["actividad"].pk}/')
            ruta = f'{self._media}/planilla.txt'
            with open(ruta, 'w', encoding='utf-8') as archivo:
                archivo.write('no es una imagen')
            self.elemento('input[type="file"][name="archivo_foto"]').send_keys(ruta)
            self.esperar('#erroresArchivos')
            self.assertIn('formato no permitido', self.elemento('#erroresArchivos').text)
            self.assertFalse(self.elemento('#revision').is_displayed())
            self.clic('#btnGuardar')
            self.assertFalse(self.elemento('#modalConfirmar').is_displayed())
            self.assertEqual(Evidencia.objects.count(), 0)

    def test_sel09_validar_evidencia(self):
        with self.caso('SEL-09', 'Validación de una evidencia por el Delegado',
                       'La evidencia queda aprobada'):
            buffer = io.BytesIO()
            Image.new('RGB', (40, 40), 'blue').save(buffer, 'PNG')
            evidencia = evidencia_pendiente(self.d, SimpleUploadedFile('respaldo.png', buffer.getvalue(), 'image/png'))
            self.entrar_como('delegado')
            self.ir(f'/actividades/validaciones/crear/?evidencia={evidencia.pk}')
            self.elegir('#id_decision', 'APROBADO')
            self.escribir_en('#id_version', '1')
            self.escribir_en('#id_observacion', 'Respaldo correcto')
            self.enviar_formulario()
            self.esperar_salida_de('/validaciones/crear/')
            evidencia.refresh_from_db()
            self.assertEqual(evidencia.estado_revision, 'APROBADO')

    def crear_meta_por_interfaz(self):
        self.entrar_como('coordinador')
        self.ir('/monitoreo/metas/nueva/')
        self.escribir_en('#id_valor_objetivo', '15')
        self.escribir_en('#id_unidad', 'visitas')
        self.escribir_en('#id_ponderador', '40')
        self.elegir('#id_id_cargo_item', self.d['cargo_item_nuevo'].pk)
        self.elegir('#id_id_periodo', self.d['vigente'].pk)
        self.fijar('#id_fecha_inicio', self.d['vigente'].fecha_inicio.isoformat())
        self.fijar('#id_fecha_termino', self.d['vigente'].fecha_termino.isoformat())
        self.enviar_formulario()
        self.esperar_texto('La meta se ha registrado correctamente')
        return Meta.objects.get(id_cargo_item=self.d['cargo_item_nuevo'])

    def test_sel10_configurar_meta(self):
        with self.caso('SEL-10', 'Configuración de una meta por período (Coordinador)',
                       'La meta aparece en el tablero de metas del período'):
            meta = self.crear_meta_por_interfaz()
            self.assertEqual(meta.id_periodo, self.d['vigente'])
            self.ir('/monitoreo/metas/tablero/')
            self.esperar_texto('Visitas a terreno')

    def test_sel11_asignar_meta(self):
        with self.caso('SEL-11', 'Asignación de la meta al funcionario del cargo',
                       'La meta aparece en el panel del Profesional'):
            meta = self.crear_meta_por_interfaz()
            self.assertTrue(Indicador.objects.filter(meta_id_meta=meta, id_funcionario=self.d['profesional']).exists())
            self.navegador.delete_all_cookies()
            self.entrar_como('profesional')
            self.esperar_texto('Visitas a terreno')

    def test_sel12_tubo_compromisos(self):
        with self.caso('SEL-12', 'Consulta del Tubo de compromisos del equipo (Delegado)',
                       'Lista el compromiso de su delegación'):
            self.entrar_como('delegado')
            self.ir('/monitoreo/tubo-equipo/')
            self.esperar_texto('ACT-PRUEBA-001')

    def test_sel13_felicitacion_con_respaldo(self):
        with self.caso('SEL-13', 'Registro de una felicitación con respaldo formal (Delegado)',
                       'Vista previa, confirmación y registro guardado'):
            self.entrar_como('delegado')
            self.ir('/actividades/retroalimentaciones/crear/')
            self.elegir('#id_tipo', 'FELICITACION')
            self.escribir_en('#id_porcentaje_impacto', '5')
            self.escribir_en('#id_canal_recepcion', 'Oficina de Partes')
            self.fijar('#id_fecha', date.today().isoformat())
            self.elegir('#id_retroalimentado', self.d['profesional'].pk)
            self.elemento('#id_archivo_respaldo').send_keys(imagen_en_disco(self._media, 'carta.png', 'green'))
            self.esperar('#vistaRespaldo')
            self.assertEqual(self.elemento('#nombreRespaldo').text, 'carta.png')
            self.clic('#btnGuardar')
            self.esperar('#modalConfirmar')
            self.assertIn('Felicitación', self.elemento('#resumenConfirmar').text)
            self.clic('#btnConfirmar')
            self.esperar_salida_de('/retroalimentaciones/crear/')
            self.assertTrue(Retroalimentacion.objects.filter(retroalimentado=self.d['profesional'], tipo='FELICITACION').exists())

    def test_sel14_cerrar_sesion(self):
        with self.caso('SEL-14', 'Cierre de sesión',
                       'Vuelve al login y las pantallas protegidas exigen iniciar sesión'):
            self.entrar_como('profesional')
            if MOVIL:
                self.clic('button[data-bs-target="#menuPrincipal"]')
            self.clic('a[data-bs-target="#modalCerrarSesion"]')
            self.clic('#modalCerrarSesion a[href*="logout"]')
            self.esperar_url('/usuarios/login')
            self.ir('/actividades/dashboard_profesional/')
            self.esperar_url('/usuarios/login')
