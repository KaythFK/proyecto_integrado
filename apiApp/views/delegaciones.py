from django.db import transaction
from django.db.models import Q
from django.forms.models import model_to_dict
from django.shortcuts import get_object_or_404
from django.urls import path, reverse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiExample, OpenApiParameter, OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from administracionApp.forms import DelegacionForm
from administracionApp.models import Delegacion
from administracionApp.views import registrar_auditoria

from ..autenticacion import ERROR
from ..excepciones import validar_formulario
from ..permissions import ROLES, permiso_por_roles
from ..serializers.delegaciones import DelegacionEscrituraSerializer, DelegacionSerializer

PermisoDelegaciones = permiso_por_roles(lectura=ROLES, escritura=('Administrador', 'Coordinador'))


class PaginacionDelegaciones(PageNumberPagination):
    page_size = 25
    page_size_query_param = 'tamano'
    max_page_size = 100


EJEMPLO = {
    'id_delegacion': 3, 'nombre': 'Delegación Centro', 'territorio': 'Centro Histórico', 'calle': 'Arturo Prat',
    'numero_calle': 451, 'responsable': 8, 'responsable_nombre': 'Carla Muñoz', 'estado': True,
}
EJEMPLO_ENTRADA = {
    'nombre': 'Delegación Centro', 'territorio': 'Centro Histórico', 'calle': 'Arturo Prat',
    'numero_calle': 451, 'responsable': 8,
}
EJEMPLO_ERROR_VALIDACION = OpenApiExample(
    'Datos inválidos', response_only=True, status_codes=['400'],
    value={'error': True, 'codigo': 400, 'mensaje': 'La solicitud tiene datos inválidos.',
           'detalle': {'nombre': ['Ya existe una delegación registrada con este nombre.']}},
)
PAGINA = inline_serializer('PaginaDelegaciones', {
    'count': serializers.IntegerField(),
    'next': serializers.URLField(allow_null=True),
    'previous': serializers.URLField(allow_null=True),
    'results': DelegacionSerializer(many=True),
})
NO_AUTENTICADO = OpenApiResponse(ERROR, description='Sin token o con un token vencido.')
SIN_PERMISO = OpenApiResponse(ERROR, description='El perfil del usuario no puede realizar esta acción.')
NO_EXISTE = OpenApiResponse(ERROR, description='No existe una delegación con ese id.')


def validar_entrada(request, delegacion=None):
    """Valida los datos enviados y devuelve el formulario de la web listo para guardar."""
    entrada = DelegacionEscrituraSerializer(delegacion, data=request.data)
    entrada.is_valid(raise_exception=True)
    datos = entrada.validated_data
    responsable = datos.get('responsable')
    formulario = DelegacionForm({**datos, 'responsable': responsable.pk if responsable else None}, instance=delegacion)
    validar_formulario(formulario)
    return formulario


@extend_schema(
    methods=['GET'], tags=['Delegaciones'], summary='Listar delegaciones', operation_id='delegaciones_listar',
    description='Lista paginada de delegaciones (25 por página). Disponible para todos los perfiles.',
    parameters=[
        OpenApiParameter('q', OpenApiTypes.STR, description='Busca por nombre o territorio.'),
        OpenApiParameter('estado', OpenApiTypes.STR, enum=['activos', 'inactivos', 'todos'],
                         description='Filtra por estado. Por defecto, activos.'),
        OpenApiParameter('page', OpenApiTypes.INT, description='Número de página.'),
        OpenApiParameter('tamano', OpenApiTypes.INT, description='Registros por página (máximo 100).'),
    ],
    responses={200: PAGINA, 400: OpenApiResponse(ERROR, description='Parámetro estado inválido.'),
               401: NO_AUTENTICADO, 403: SIN_PERMISO, 404: OpenApiResponse(ERROR, description='La página no existe.')},
    examples=[OpenApiExample('Delegaciones', response_only=True, status_codes=['200'],
                             value={'count': 1, 'next': None, 'previous': None, 'results': [EJEMPLO]})],
)
@extend_schema(
    methods=['POST'], tags=['Delegaciones'], summary='Registrar una delegación', operation_id='delegaciones_registrar',
    description='Registra una delegación activa. Solo Administrador y Coordinador. El nombre no puede repetirse.',
    request=DelegacionEscrituraSerializer,
    responses={201: DelegacionSerializer, 400: OpenApiResponse(ERROR, description='Datos inválidos o repetidos.'),
               401: NO_AUTENTICADO, 403: SIN_PERMISO},
    examples=[OpenApiExample('Nueva delegación', value=EJEMPLO_ENTRADA, request_only=True),
              OpenApiExample('Delegación registrada', value=EJEMPLO, response_only=True, status_codes=['201']),
              EJEMPLO_ERROR_VALIDACION],
)
@api_view(['GET', 'POST'])
@permission_classes([PermisoDelegaciones])
def delegaciones_lista(request):
    if request.method == 'GET':
        delegaciones = Delegacion.objects.select_related('responsable').order_by('nombre', 'id_delegacion')
        estado = (request.query_params.get('estado') or 'activos').lower()
        if estado == 'activos':
            delegaciones = delegaciones.filter(estado=True)
        elif estado == 'inactivos':
            delegaciones = delegaciones.filter(estado=False)
        elif estado != 'todos':
            return Response({'error': True, 'codigo': 400, 'mensaje': 'El parámetro estado debe ser activos, inactivos o todos.'},
                            status=status.HTTP_400_BAD_REQUEST)
        consulta = (request.query_params.get('q') or '').strip()
        if consulta:
            delegaciones = delegaciones.filter(Q(nombre__icontains=consulta) | Q(territorio__icontains=consulta))
        paginador = PaginacionDelegaciones()
        pagina = paginador.paginate_queryset(delegaciones, request)
        return paginador.get_paginated_response(DelegacionSerializer(pagina, many=True).data)

    formulario = validar_entrada(request)
    with transaction.atomic():
        delegacion = formulario.save(commit=False)
        delegacion.estado = True
        delegacion.save()
        registrar_auditoria(request, 'CREACION', 'Delegacion', delegacion)
    ubicacion = reverse('api:delegacion_detalle', args=[delegacion.pk])
    return Response(DelegacionSerializer(delegacion).data, status=status.HTTP_201_CREATED, headers={'Location': ubicacion})


@extend_schema(
    methods=['GET'], tags=['Delegaciones'], summary='Consultar una delegación', operation_id='delegaciones_consultar',
    description='Detalle de una delegación. Disponible para todos los perfiles.',
    responses={200: DelegacionSerializer, 401: NO_AUTENTICADO, 403: SIN_PERMISO, 404: NO_EXISTE},
    examples=[OpenApiExample('Delegación', value=EJEMPLO, response_only=True, status_codes=['200'])],
)
@extend_schema(
    methods=['PUT'], tags=['Delegaciones'], summary='Modificar una delegación', operation_id='delegaciones_modificar',
    description='Reemplaza los datos de la delegación. Solo Administrador y Coordinador. El cambio queda en la auditoría.',
    request=DelegacionEscrituraSerializer,
    responses={200: DelegacionSerializer, 400: OpenApiResponse(ERROR, description='Datos inválidos o repetidos.'),
               401: NO_AUTENTICADO, 403: SIN_PERMISO, 404: NO_EXISTE},
    examples=[OpenApiExample('Datos actualizados', value=EJEMPLO_ENTRADA, request_only=True),
              OpenApiExample('Delegación modificada', value=EJEMPLO, response_only=True, status_codes=['200']),
              EJEMPLO_ERROR_VALIDACION],
)
@extend_schema(
    methods=['DELETE'], tags=['Delegaciones'], summary='Desactivar una delegación', operation_id='delegaciones_desactivar',
    description='Borrado lógico: la delegación queda inactiva y se conserva su historial. Solo Administrador y Coordinador.',
    responses={
        200: inline_serializer('DelegacionDesactivada', {'mensaje': serializers.CharField(), 'delegacion': DelegacionSerializer()}),
        401: NO_AUTENTICADO, 403: SIN_PERMISO, 404: NO_EXISTE,
    },
    examples=[OpenApiExample('Delegación desactivada', response_only=True, status_codes=['200'],
                             value={'mensaje': 'Delegación desactivada. Su historial se conserva.',
                                    'delegacion': {**EJEMPLO, 'estado': False}})],
)
@api_view(['GET', 'PUT', 'DELETE'])
@permission_classes([PermisoDelegaciones])
def delegacion_detalle(request, pk):
    delegacion = get_object_or_404(Delegacion.objects.select_related('responsable'), pk=pk)

    if request.method == 'GET':
        return Response(DelegacionSerializer(delegacion).data)

    anterior = model_to_dict(delegacion)
    if request.method == 'PUT':
        formulario = validar_entrada(request, delegacion)
        with transaction.atomic():
            delegacion = formulario.save()
            registrar_auditoria(request, 'EDICION', 'Delegacion', delegacion, anterior)
        return Response(DelegacionSerializer(delegacion).data)

    if not delegacion.estado:
        return Response({'mensaje': 'La delegación ya estaba desactivada.', 'delegacion': DelegacionSerializer(delegacion).data})
    with transaction.atomic():
        delegacion.estado = False
        delegacion.save(update_fields=['estado'])
        registrar_auditoria(request, 'CAMBIO_ESTADO', 'Delegacion', delegacion, anterior)
    return Response({'mensaje': 'Delegación desactivada. Su historial se conserva.',
                     'delegacion': DelegacionSerializer(delegacion).data})


rutas = [
    path('delegaciones/', delegaciones_lista, name='delegaciones_lista'),
    path('delegaciones/<int:pk>/', delegacion_detalle, name='delegacion_detalle'),
]
