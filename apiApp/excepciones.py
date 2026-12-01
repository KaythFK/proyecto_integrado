import logging

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError
from django.http import Http404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.exceptions import NotFound, ParseError, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import exception_handler
from rest_framework_simplejwt.exceptions import InvalidToken

logger = logging.getLogger(__name__)

MENSAJES = {
    400: 'La solicitud tiene datos inválidos.',
    401: 'Debe autenticarse con un token válido.',
    403: 'No tiene permiso para realizar esta acción.',
    404: 'El recurso solicitado no existe.',
    405: 'Método no permitido en este recurso.',
    415: 'El cuerpo de la solicitud debe enviarse en formato JSON.',
    429: 'Demasiadas solicitudes. Intente nuevamente en unos minutos.',
    500: 'Error interno del servidor. El incidente quedó registrado.',
}


def cuerpo_error(codigo, mensaje=None, detalle=None):
    cuerpo = {'error': True, 'codigo': codigo, 'mensaje': mensaje or MENSAJES.get(codigo, 'Error en la solicitud.')}
    if detalle:
        cuerpo['detalle'] = detalle
    return cuerpo


def validar_formulario(formulario, renombrar=None):
    """Aplica las reglas de un formulario de la web y entrega sus errores con el formato de la API."""
    if formulario.is_valid():
        return
    nombres = {'__all__': 'no_field_errors', **(renombrar or {})}
    raise ValidationError({nombres.get(campo, campo): list(errores) for campo, errores in formulario.errors.items()})


def manejar_excepcion(exc, context):
    """Toda respuesta de error de la API sale en JSON con el mismo formato y sin trazas internas."""
    if isinstance(exc, ParseError):
        exc = ParseError('El cuerpo de la solicitud no es un JSON válido.')
    if isinstance(exc, Http404):
        exc = NotFound(MENSAJES[404])
    if isinstance(exc, DjangoValidationError):
        exc = ValidationError(exc.message_dict if hasattr(exc, 'error_dict') else {'no_field_errors': exc.messages})

    respuesta = exception_handler(exc, context)
    if respuesta is not None:
        codigo = respuesta.status_code
        datos = respuesta.data
        if codigo == status.HTTP_429_TOO_MANY_REQUESTS:
            respuesta.data = cuerpo_error(codigo)
        elif isinstance(exc, InvalidToken):
            respuesta.data = cuerpo_error(codigo, 'El token es inválido, venció o ya fue utilizado. Solicite uno nuevo en /api/token/.')
        elif isinstance(datos, dict) and 'detail' in datos:
            respuesta.data = cuerpo_error(codigo, str(datos['detail']))
        else:
            respuesta.data = cuerpo_error(codigo, detalle=datos)
        return respuesta

    if isinstance(exc, IntegrityError):
        return Response(
            cuerpo_error(400, 'Los datos entran en conflicto con un registro existente o con uno relacionado.'),
            status=status.HTTP_400_BAD_REQUEST,
        )

    logger.exception('Error no controlado en la API', exc_info=exc)
    return Response(cuerpo_error(500), status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@extend_schema(exclude=True)
@api_view(['GET', 'POST', 'PUT', 'PATCH', 'DELETE'])
@authentication_classes([])
@permission_classes([AllowAny])
def ruta_no_encontrada(request, ruta=''):
    raise NotFound('La ruta solicitada no existe en la API. Revise la documentación en /api/swagger/.')
