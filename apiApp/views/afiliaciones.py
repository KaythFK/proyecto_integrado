from django.db import transaction
from django.db.models import Q
from django.forms.models import model_to_dict
from django.shortcuts import get_object_or_404
from django.urls import path, reverse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import (
    OpenApiExample,
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    inline_serializer,
)
from rest_framework import serializers, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from administracionApp.models import Profesional
from comunidadApp.models import AfiliacionVecino, OrganizacionComunitaria

from ..autenticacion import ERROR
from ..permissions import ROLES, delegacion_de, es_administrador, permiso_por_roles
from ..serializers.afiliaciones import (
    AfiliacionVecinoEscrituraSerializer,
    AfiliacionVecinoSerializer,
)

PermisoAfiliaciones = permiso_por_roles(
    lectura=ROLES,
    escritura=('Administrador', 'Profesional'),
)


class PaginacionAfiliaciones(PageNumberPagination):
    page_size = 25
    page_size_query_param = 'tamano'
    max_page_size = 100


def _registrar_auditoria_api(request, evento, objeto_instancia, datos_anteriores=None):
    """Registra auditoría si el usuario autenticado tiene perfil de Profesional asociado."""
    try:
        profesional_actual = Profesional.objects.filter(usuario=request.user).first()
        if profesional_actual is None:
            return
        from administracionApp.views import registrar_auditoria
        registrar_auditoria(request, evento, 'AfiliacionVecino', objeto_instancia, datos_anteriores)
    except Exception:
        pass


def _queryset_afiliaciones_usuario(request):
    """
    Si el usuario es Delegado, limita a las afiliaciones de organizaciones de su delegación
    o de organizaciones funcionales.
    """
    queryset = AfiliacionVecino.objects.select_related(
        'vecino',
        'organizacion',
        'organizacion__id_delegacion',
    ).order_by('-id_afiliacion')

    if es_administrador(request.user):
        return queryset

    if request.user.groups.filter(name='Delegado').exists():
        delegacion = delegacion_de(request.user)
        if delegacion is None:
            return queryset.none()
        return queryset.filter(
            Q(organizacion__id_delegacion=delegacion)
            | Q(organizacion__tipo=OrganizacionComunitaria.TipoOrganizacion.FUNCIONAL)
        )

    return queryset


def _validar_acceso_organizacion_escritura(request, organizacion):
    """Verifica que un Delegado no registre ni modifique afiliaciones en organizaciones territoriales de otra delegación."""
    if es_administrador(request.user):
        return
    if request.user.groups.filter(name='Delegado').exists():
        delegacion_usuario = delegacion_de(request.user)
        if delegacion_usuario is None:
            raise PermissionDenied('Su usuario Delegado no tiene una delegación asignada.')
        es_funcional = organizacion.tipo == OrganizacionComunitaria.TipoOrganizacion.FUNCIONAL
        misma_delegacion = organizacion.id_delegacion_id == delegacion_usuario.pk
        if not (es_funcional or misma_delegacion):
            raise PermissionDenied('Solo puede gestionar afiliaciones de su delegación o de organizaciones funcionales.')


EJEMPLO_AFILIACION_LECTURA = {
    'id_afiliacion': 12,
    'vecino': 15,
    'vecino_rut': '**.***.678-5',
    'vecino_nombre': 'María José Rojas Pérez',
    'organizacion': 4,
    'organizacion_nombre': 'Junta de Vecinos Las Compañías',
    'organizacion_tipo': 'TERRITORIAL',
    'cargo_organizacion': 'Secretaria',
    'fecha_ingreso': '2026-03-10',
    'estado': True,
}

EJEMPLO_AFILIACION_ENTRADA = {
    'vecino': 15,
    'organizacion': 4,
    'cargo_organizacion': 'Secretaria',
    'fecha_ingreso': '2026-03-10',
}

EJEMPLO_ERROR_AFILIACION = OpenApiExample(
    'Afiliación inválida o duplicada',
    response_only=True,
    status_codes=['400'],
    value={
        'error': True,
        'codigo': 400,
        'mensaje': 'La solicitud tiene datos inválidos.',
        'detalle': {
            'non_field_errors': [
                'El vecino ya cuenta con una afiliación activa en esta organización comunitaria.'
            ]
        },
    },
)

PAGINA_AFILIACION = inline_serializer('PaginaAfiliaciones', {
    'count': serializers.IntegerField(),
    'next': serializers.URLField(allow_null=True),
    'previous': serializers.URLField(allow_null=True),
    'results': AfiliacionVecinoSerializer(many=True),
})

NO_AUTENTICADO = OpenApiResponse(ERROR, description='Sin token o con un token vencido.')
SIN_PERMISO = OpenApiResponse(ERROR, description='El perfil del usuario no puede realizar esta acción.')
NO_EXISTE = OpenApiResponse(ERROR, description='No existe una afiliación con ese id.')


@extend_schema(
    methods=['GET'],
    tags=['Afiliaciones de Vecinos'],
    summary='Listar afiliaciones de vecinos',
    operation_id='afiliaciones_listar',
    description=(
        'Consulta paginada de afiliaciones entre vecinos y organizaciones comunitarias (25 por página). '
        'Permite filtrar por vecino, organización, estado y búsqueda general.'
    ),
    parameters=[
        OpenApiParameter('q', OpenApiTypes.STR, description='Busca por nombre del vecino, organización o cargo. El Administrador también puede buscar por RUT.'),
        OpenApiParameter('vecino', OpenApiTypes.INT, description='Filtra por ID de vecino.'),
        OpenApiParameter('organizacion', OpenApiTypes.INT, description='Filtra por ID de organización comunitaria.'),
        OpenApiParameter(
            'estado',
            OpenApiTypes.STR,
            enum=['activos', 'inactivos', 'todos'],
            description='Filtra por estado de la afiliación. Por defecto, activos.',
        ),
        OpenApiParameter('page', OpenApiTypes.INT, description='Número de página.'),
        OpenApiParameter('tamano', OpenApiTypes.INT, description='Registros por página (máximo 100).'),
    ],
    responses={200: PAGINA_AFILIACION, 400: OpenApiResponse(ERROR, description='Parámetro inválido.'), 401: NO_AUTENTICADO, 403: SIN_PERMISO},
    examples=[
        OpenApiExample('Afiliación listada', value=EJEMPLO_AFILIACION_LECTURA, response_only=True, status_codes=['200']),
    ],
)
@extend_schema(
    methods=['POST'],
    tags=['Afiliaciones de Vecinos'],
    summary='Registrar afiliación de vecino',
    operation_id='afiliaciones_registrar',
    description=(
        'Transacción que registra la afiliación de un vecino activo a una organización comunitaria activa, '
        'evitando duplicados activos en la misma organización. Solo Administrador y Profesional.'
    ),
    request=AfiliacionVecinoEscrituraSerializer,
    responses={
        201: AfiliacionVecinoSerializer,
        400: OpenApiResponse(ERROR, description='Datos inválidos, entidad inactiva o afiliación duplicada.'),
        401: NO_AUTENTICADO,
        403: SIN_PERMISO,
    },
    examples=[
        OpenApiExample('Registrar afiliación', value=EJEMPLO_AFILIACION_ENTRADA, request_only=True),
        OpenApiExample('Afiliación registrada', value=EJEMPLO_AFILIACION_LECTURA, response_only=True, status_codes=['201']),
        EJEMPLO_ERROR_AFILIACION,
    ],
)
@api_view(['GET', 'POST'])
@permission_classes([PermisoAfiliaciones])
def afiliaciones_lista(request):
    if request.method == 'GET':
        afiliaciones = _queryset_afiliaciones_usuario(request)
        estado = (request.query_params.get('estado') or 'activos').lower()
        if estado == 'activos':
            afiliaciones = afiliaciones.filter(estado=True)
        elif estado == 'inactivos':
            afiliaciones = afiliaciones.filter(estado=False)
        elif estado != 'todos':
            return Response(
                {
                    'error': True,
                    'codigo': 400,
                    'mensaje': 'El parámetro estado debe ser activos, inactivos o todos.',
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        vecino_id = (request.query_params.get('vecino') or '').strip()
        if vecino_id:
            if not vecino_id.isdigit():
                return Response(
                    {'error': True, 'codigo': 400, 'mensaje': 'El parámetro vecino debe ser un número entero.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            afiliaciones = afiliaciones.filter(vecino_id=int(vecino_id))

        organizacion_id = (request.query_params.get('organizacion') or '').strip()
        if organizacion_id:
            if not organizacion_id.isdigit():
                return Response(
                    {'error': True, 'codigo': 400, 'mensaje': 'El parámetro organizacion debe ser un número entero.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            afiliaciones = afiliaciones.filter(organizacion_id=int(organizacion_id))

        consulta = (request.query_params.get('q') or '').strip()
        if consulta:
            filtro = (
                Q(vecino__nombres__icontains=consulta)
                | Q(vecino__apellido_paterno__icontains=consulta)
                | Q(organizacion__nombre__icontains=consulta)
                | Q(cargo_organizacion__icontains=consulta)
            )
            if es_administrador(request.user):
                filtro |= Q(vecino__rut__icontains=consulta)
            afiliaciones = afiliaciones.filter(filtro).distinct()

        paginador = PaginacionAfiliaciones()
        pagina = paginador.paginate_queryset(afiliaciones, request)
        datos = AfiliacionVecinoSerializer(pagina, many=True, context={'request': request}).data
        return paginador.get_paginated_response(datos)

    entrada = AfiliacionVecinoEscrituraSerializer(data=request.data)
    entrada.is_valid(raise_exception=True)

    organizacion = entrada.validated_data['organizacion']
    _validar_acceso_organizacion_escritura(request, organizacion)

    with transaction.atomic():
        afiliacion = entrada.save(estado=True)
        _registrar_auditoria_api(request, 'CREACION', afiliacion)

    ubicacion = reverse('api:afiliacion_detalle', args=[afiliacion.pk])
    return Response(
        AfiliacionVecinoSerializer(afiliacion, context={'request': request}).data,
        status=status.HTTP_201_CREATED,
        headers={'Location': ubicacion},
    )


@extend_schema(
    methods=['GET'],
    tags=['Afiliaciones de Vecinos'],
    summary='Consultar una afiliación',
    operation_id='afiliaciones_consultar',
    description='Obtiene el detalle de una afiliación de vecino.',
    responses={200: AfiliacionVecinoSerializer, 401: NO_AUTENTICADO, 403: SIN_PERMISO, 404: NO_EXISTE},
    examples=[
        OpenApiExample('Detalle afiliación', value=EJEMPLO_AFILIACION_LECTURA, response_only=True, status_codes=['200']),
    ],
)
@extend_schema(
    methods=['PUT'],
    tags=['Afiliaciones de Vecinos'],
    summary='Modificar una afiliación',
    operation_id='afiliaciones_modificar',
    description='Modifica el cargo, fecha de ingreso o datos asociados de una afiliación existente. Solo Administrador y Profesional.',
    request=AfiliacionVecinoEscrituraSerializer,
    responses={
        200: AfiliacionVecinoSerializer,
        400: OpenApiResponse(ERROR, description='Datos inválidos o afiliación duplicada.'),
        401: NO_AUTENTICADO,
        403: SIN_PERMISO,
        404: NO_EXISTE,
    },
    examples=[
        OpenApiExample('Actualizar afiliación', value=EJEMPLO_AFILIACION_ENTRADA, request_only=True),
        OpenApiExample('Afiliación actualizada', value=EJEMPLO_AFILIACION_LECTURA, response_only=True, status_codes=['200']),
        EJEMPLO_ERROR_AFILIACION,
    ],
)
@extend_schema(
    methods=['DELETE'],
    tags=['Afiliaciones de Vecinos'],
    summary='Desactivar o eliminar una afiliación',
    operation_id='afiliaciones_desactivar',
    description='Desactiva la afiliación del vecino (estado=False) conservando su historial en el sistema. Solo Administrador y Profesional.',
    responses={
        200: inline_serializer(
            'AfiliacionDesactivada',
            {
                'mensaje': serializers.CharField(),
                'afiliacion': AfiliacionVecinoSerializer(),
            },
        ),
        401: NO_AUTENTICADO,
        403: SIN_PERMISO,
        404: NO_EXISTE,
    },
    examples=[
        OpenApiExample(
            'Afiliación desactivada',
            response_only=True,
            status_codes=['200'],
            value={
                'mensaje': 'Afiliación desactivada. Su historial se conserva.',
                'afiliacion': EJEMPLO_AFILIACION_LECTURA,
            },
        ),
    ],
)
@api_view(['GET', 'PUT', 'DELETE'])
@permission_classes([PermisoAfiliaciones])
def afiliacion_detalle(request, pk):
    afiliacion = get_object_or_404(_queryset_afiliaciones_usuario(request), pk=pk)

    if request.method == 'GET':
        return Response(AfiliacionVecinoSerializer(afiliacion, context={'request': request}).data)

    if request.method == 'PUT':
        _validar_acceso_organizacion_escritura(request, afiliacion.organizacion)
        entrada = AfiliacionVecinoEscrituraSerializer(afiliacion, data=request.data)
        entrada.is_valid(raise_exception=True)
        _validar_acceso_organizacion_escritura(request, entrada.validated_data['organizacion'])

        with transaction.atomic():
            anterior = model_to_dict(afiliacion)
            afiliacion = entrada.save()
            _registrar_auditoria_api(request, 'EDICION', afiliacion, anterior)

        return Response(AfiliacionVecinoSerializer(afiliacion, context={'request': request}).data)

    # DELETE -> baja lógica conservando historial
    _validar_acceso_organizacion_escritura(request, afiliacion.organizacion)
    if not afiliacion.estado:
        return Response(
            {
                'mensaje': 'La afiliación ya estaba desactivada.',
                'afiliacion': AfiliacionVecinoSerializer(afiliacion, context={'request': request}).data,
            }
        )

    with transaction.atomic():
        anterior = model_to_dict(afiliacion)
        afiliacion.estado = False
        afiliacion.save(update_fields=['estado'])
        _registrar_auditoria_api(request, 'CAMBIO_ESTADO', afiliacion, anterior)

    return Response(
        {
            'mensaje': 'Afiliación desactivada. Su historial se conserva.',
            'afiliacion': AfiliacionVecinoSerializer(afiliacion, context={'request': request}).data,
        }
    )


rutas = [
    path('afiliaciones/', afiliaciones_lista, name='afiliaciones_lista'),
    path('afiliaciones/<int:pk>/', afiliacion_detalle, name='afiliacion_detalle'),
]