from django.db import transaction
from django.db.models import Q
from django.forms.models import model_to_dict
from django.shortcuts import get_object_or_404
from django.urls import path, reverse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiExample, OpenApiParameter, OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from administracionApp.models import Vecino
from administracionApp.views import registrar_auditoria

from ..autenticacion import ERROR
from ..permissions import ROLES, es_administrador, permiso_por_roles
from ..serializers.vecinos import VecinoCompletoSerializer, VecinoEscrituraSerializer, VecinoPublicoSerializer

PermisoVecinos = permiso_por_roles(lectura=ROLES, escritura=('Administrador', 'Profesional'))


class PaginacionVecinos(PageNumberPagination):
    page_size = 25
    page_size_query_param = 'tamano'
    max_page_size = 100


def serializer_de_lectura(request):
    return VecinoCompletoSerializer if es_administrador(request.user) else VecinoPublicoSerializer


EJEMPLO_COMPLETO = {
    'id_vecino': 15, 'rut': '12.345.678-5', 'nombres': 'María José', 'apellido_paterno': 'Rojas',
    'apellido_materno': 'Pérez', 'telefono': '+56912345678', 'correo': 'mrojas@correo.cl', 'estado': True,
}
EJEMPLO_PUBLICO = {
    'id_vecino': 15, 'rut': '**.***.678-5', 'nombres': 'María José', 'apellido_paterno': 'Rojas',
    'apellido_materno': 'Pérez', 'estado': True,
}
EJEMPLO_ENTRADA = {
    'rut': '12345678-5', 'nombres': 'María José', 'apellido_paterno': 'Rojas',
    'apellido_materno': 'Pérez', 'telefono': '+56912345678', 'correo': 'mrojas@correo.cl',
}
EJEMPLOS_LECTURA = [
    OpenApiExample('Administrador (todos los campos)', value=EJEMPLO_COMPLETO, response_only=True),
    OpenApiExample('Otros perfiles (sin datos sensibles)', value=EJEMPLO_PUBLICO, response_only=True),
]
EJEMPLO_ERROR_VALIDACION = OpenApiExample(
    'Datos inválidos', response_only=True, status_codes=['400'],
    value={'error': True, 'codigo': 400, 'mensaje': 'La solicitud tiene datos inválidos.',
           'detalle': {'rut': ['El RUT no es válido: el dígito verificador no corresponde.']}},
)
PAGINA = inline_serializer('PaginaVecinos', {
    'count': serializers.IntegerField(),
    'next': serializers.URLField(allow_null=True),
    'previous': serializers.URLField(allow_null=True),
    'results': VecinoCompletoSerializer(many=True),
})
EJEMPLOS_LISTA = [
    OpenApiExample('Administrador (todos los campos)', response_only=True, status_codes=['200'],
                   value={'count': 1, 'next': None, 'previous': None, 'results': [EJEMPLO_COMPLETO]}),
    OpenApiExample('Otros perfiles (sin datos sensibles)', response_only=True, status_codes=['200'],
                   value={'count': 1, 'next': None, 'previous': None, 'results': [EJEMPLO_PUBLICO]}),
]
NO_AUTENTICADO = OpenApiResponse(ERROR, description='Sin token o con un token vencido.')
SIN_PERMISO = OpenApiResponse(ERROR, description='El perfil del usuario no puede realizar esta acción.')
NO_EXISTE = OpenApiResponse(ERROR, description='No existe un vecino con ese id.')


@extend_schema(
    methods=['GET'], tags=['Vecinos'], summary='Listar vecinos', operation_id='vecinos_listar',
    description=(
        'Lista paginada de vecinos (25 por página). Disponible para todos los perfiles. '
        'El Administrador recibe todos los campos; los demás perfiles reciben el RUT enmascarado y sin teléfono ni correo.'
    ),
    parameters=[
        OpenApiParameter('q', OpenApiTypes.STR, description='Busca por nombres o apellido paterno. El Administrador también puede buscar por RUT.'),
        OpenApiParameter('estado', OpenApiTypes.STR, enum=['activos', 'inactivos', 'todos'],
                         description='Filtra por estado. Por defecto, activos.'),
        OpenApiParameter('page', OpenApiTypes.INT, description='Número de página.'),
        OpenApiParameter('tamano', OpenApiTypes.INT, description='Registros por página (máximo 100).'),
    ],
    responses={200: PAGINA, 400: OpenApiResponse(ERROR, description='Parámetro estado inválido.'),
               401: NO_AUTENTICADO, 403: SIN_PERMISO},
    examples=EJEMPLOS_LISTA,
)
@extend_schema(
    methods=['POST'], tags=['Vecinos'], summary='Registrar un vecino', operation_id='vecinos_registrar',
    description='Registra un vecino activo. Solo Administrador y Profesional. Valida el RUT con su dígito verificador y que RUT y correo no se repitan.',
    request=VecinoEscrituraSerializer,
    responses={201: VecinoCompletoSerializer, 400: OpenApiResponse(ERROR, description='Datos inválidos o repetidos.'),
               401: NO_AUTENTICADO, 403: SIN_PERMISO},
    examples=[OpenApiExample('Nuevo vecino', value=EJEMPLO_ENTRADA, request_only=True),
              OpenApiExample('Vecino registrado', value=EJEMPLO_COMPLETO, response_only=True, status_codes=['201']),
              EJEMPLO_ERROR_VALIDACION],
)
@api_view(['GET', 'POST'])
@permission_classes([PermisoVecinos])
def vecinos_lista(request):
    if request.method == 'GET':
        vecinos = Vecino.objects.all().order_by('apellido_paterno', 'nombres', 'id_vecino')
        estado = (request.query_params.get('estado') or 'activos').lower()
        if estado == 'activos':
            vecinos = vecinos.filter(estado=True)
        elif estado == 'inactivos':
            vecinos = vecinos.filter(estado=False)
        elif estado != 'todos':
            return Response({'error': True, 'codigo': 400, 'mensaje': 'El parámetro estado debe ser activos, inactivos o todos.'},
                            status=status.HTTP_400_BAD_REQUEST)
        consulta = (request.query_params.get('q') or '').strip()
        if consulta:
            filtro = Q(nombres__icontains=consulta) | Q(apellido_paterno__icontains=consulta)
            if es_administrador(request.user):
                filtro |= Q(rut__icontains=consulta)
            vecinos = vecinos.filter(filtro)
        paginador = PaginacionVecinos()
        pagina = paginador.paginate_queryset(vecinos, request)
        return paginador.get_paginated_response(serializer_de_lectura(request)(pagina, many=True).data)

    entrada = VecinoEscrituraSerializer(data=request.data)
    entrada.is_valid(raise_exception=True)
    vecino = entrada.save(estado=True)
    registrar_auditoria(request, 'CREACION', 'Vecino', vecino)
    ubicacion = reverse('api:vecino_detalle', args=[vecino.pk])
    return Response(serializer_de_lectura(request)(vecino).data, status=status.HTTP_201_CREATED, headers={'Location': ubicacion})


@extend_schema(
    methods=['GET'], tags=['Vecinos'], summary='Consultar un vecino', operation_id='vecinos_consultar',
    description='Detalle de un vecino. El Administrador ve todos los campos; los demás perfiles, la versión sin datos sensibles.',
    responses={200: VecinoCompletoSerializer, 401: NO_AUTENTICADO, 403: SIN_PERMISO, 404: NO_EXISTE},
    examples=EJEMPLOS_LECTURA,
)
@extend_schema(
    methods=['PUT'], tags=['Vecinos'], summary='Modificar un vecino', operation_id='vecinos_modificar',
    description='Reemplaza los datos del vecino. Solo Administrador y Profesional. El cambio queda en la auditoría con el valor anterior y el nuevo.',
    request=VecinoEscrituraSerializer,
    responses={200: VecinoCompletoSerializer, 400: OpenApiResponse(ERROR, description='Datos inválidos o repetidos.'),
               401: NO_AUTENTICADO, 403: SIN_PERMISO, 404: NO_EXISTE},
    examples=[OpenApiExample('Datos actualizados', value=EJEMPLO_ENTRADA, request_only=True),
              OpenApiExample('Vecino modificado', value=EJEMPLO_COMPLETO, response_only=True, status_codes=['200']),
              EJEMPLO_ERROR_VALIDACION],
)
@extend_schema(
    methods=['DELETE'], tags=['Vecinos'], summary='Desactivar un vecino', operation_id='vecinos_desactivar',
    description=(
        'Borrado lógico: el vecino queda inactivo y se conserva su historial de atenciones y afiliaciones. '
        'Solo el Administrador puede desactivar vecinos.'
    ),
    responses={
        200: inline_serializer('VecinoDesactivado', {'mensaje': serializers.CharField(), 'vecino': VecinoCompletoSerializer()}),
        401: NO_AUTENTICADO, 403: SIN_PERMISO, 404: NO_EXISTE,
    },
    examples=[OpenApiExample('Vecino desactivado', response_only=True, status_codes=['200'],
                             value={'mensaje': 'Vecino desactivado. Su historial se conserva.',
                                    'vecino': {**EJEMPLO_COMPLETO, 'estado': False}})],
)
@api_view(['GET', 'PUT', 'DELETE'])
@permission_classes([PermisoVecinos])
def vecino_detalle(request, pk):
    vecino = get_object_or_404(Vecino, pk=pk)

    if request.method == 'GET':
        return Response(serializer_de_lectura(request)(vecino).data)

    if request.method == 'PUT':
        anterior = model_to_dict(vecino)
        entrada = VecinoEscrituraSerializer(vecino, data=request.data)
        entrada.is_valid(raise_exception=True)
        vecino = entrada.save()
        registrar_auditoria(request, 'EDICION', 'Vecino', vecino, anterior)
        return Response(serializer_de_lectura(request)(vecino).data)

    if not es_administrador(request.user):
        raise PermissionDenied('Solo el perfil Administrador puede desactivar vecinos.')
    if not vecino.estado:
        return Response({'mensaje': 'El vecino ya estaba desactivado.', 'vecino': VecinoCompletoSerializer(vecino).data})
    with transaction.atomic():
        anterior = model_to_dict(vecino)
        vecino.estado = False
        vecino.save(update_fields=['estado'])
        registrar_auditoria(request, 'CAMBIO_ESTADO', 'Vecino', vecino, anterior)
    return Response({'mensaje': 'Vecino desactivado. Su historial se conserva.', 'vecino': VecinoCompletoSerializer(vecino).data})


rutas = [
    path('vecinos/', vecinos_lista, name='vecinos_lista'),
    path('vecinos/<int:pk>/', vecino_detalle, name='vecino_detalle'),
]
