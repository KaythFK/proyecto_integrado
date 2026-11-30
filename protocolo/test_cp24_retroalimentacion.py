from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO
from PIL import Image
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase
from django.urls import reverse, resolve

from actividadApp.forms import RetroalimentacionForm
from actividadApp.models import Retroalimentacion
from actividadApp.views import crear_retroalimentacion


def _crear_imagen_prueba(nombre="respaldo.jpg"):
    buffer = BytesIO()
    Image.new("RGB", (40, 40), color=(0, 128, 0)).save(buffer, format="JPEG")
    buffer.seek(0)
    return SimpleUploadedFile(nombre, buffer.read(), content_type="image/jpeg")


class RetroalimentacionFormTests(SimpleTestCase):
    """CP-24-001: Validación de campos obligatorios, rango de impacto, fecha y respaldo en RetroalimentacionForm."""

    def test_campos_obligatorios_y_reglas_validacion(self):
        # 1. Formulario vacío debe rechazarse y marcar campos obligatorios
        form_vacio = RetroalimentacionForm(data={})
        self.assertFalse(form_vacio.is_valid())
        for campo in ["tipo", "porcentaje_impacto", "canal_recepcion", "fecha", "retroalimentado", "archivo_respaldo"]:
            self.assertIn(campo, form_vacio.errors)

        # 2. Porcentaje de impacto fuera de rango (<= 0 o > 30) y fecha futura deben fallar
        form_invalido = RetroalimentacionForm(
            data={
                "tipo": "FELICITACION",
                "porcentaje_impacto": "35.00",
                "canal_recepcion": "   ",
                "fecha": (date.today() + timedelta(days=5)).isoformat(),
            },
            files={"archivo_respaldo": _crear_imagen_prueba()},
        )
        self.assertFalse(form_invalido.is_valid())
        self.assertIn("porcentaje_impacto", form_invalido.errors)
        self.assertIn("canal_recepcion", form_invalido.errors)
        self.assertIn("fecha", form_invalido.errors)


class RetroalimentacionSeguridadYModeloTests(TestCase):
    """CP-24-002: Resolución estructural, bloqueo anónimo y atributos del modelo Retroalimentacion."""

    def test_acceso_anonimo_y_estructura_modelo(self):
        # 1. La vista crear_retroalimentacion resuelve correctamente y exige sesión (HTTP 302)
        url = reverse("actividadApp:crear_retroalimentacion")
        self.assertEqual(resolve(url).func, crear_retroalimentacion)
        respuesta = self.client.get(url)
        self.assertEqual(respuesta.status_code, 302)

        # 2. Instancia de Retroalimentacion con imagen de respaldo conserva estado activo por defecto
        retro = Retroalimentacion(
            tipo="FELICITACION",
            porcentaje_impacto=Decimal("10.00"),
            archivo_respaldo=_crear_imagen_prueba(),
            canal_recepcion="Oficina de Partes",
            fecha=date.today(),
        )
        self.assertTrue(retro.estado)
        self.assertEqual(retro.porcentaje_impacto, Decimal("10.00"))
        self.assertTrue(bool(retro.archivo_respaldo))