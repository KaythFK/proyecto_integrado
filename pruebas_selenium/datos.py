"""Datos de prueba para Selenium: se crean en la base temporal de cada caso y se descartan al terminar."""
from datetime import date, timedelta

from django.contrib.auth.models import Group, User

from administracionApp.models import Cargo, CargoItem, CatalagoItem, Delegacion, Periodo, Profesional
from actividadApp.models import Actividad, Evidencia
from comunidadApp.models import OrganizacionComunitaria
from monitoreoApp.models import Indicador, Meta
from protocolo.datos import crear
from tuboApp.models import Compromiso

CLAVE = 'Prueba.Selenium.2026'


def periodo(nombre, inicio, termino):
    return Periodo.objects.create(nombre=nombre, fecha_inicio=inicio, fecha_termino=termino, dias_computables=20,
                                  umbral_regular=60, umbral_exelencia=90, version_parametros=1, estado=True)


def usuario(correo, rol, nombres, delegacion, cargo, rut):
    cuenta = User.objects.create_user(correo, email=correo, password=CLAVE, first_name=nombres)
    cuenta.groups.add(Group.objects.get_or_create(name=rol)[0])
    perfil = Profesional.objects.create(rut=rut, nombres=nombres, apellido_paterno='Prueba', correo=correo,
                                        id_cargo=cargo, id_delegacion=delegacion, usuario=cuenta)
    return perfil


def preparar():
    hoy = date.today()
    d = {}
    d['delegacion'] = Delegacion.objects.create(nombre='La Pampa', territorio='La Pampa')
    d['otra_delegacion'] = Delegacion.objects.create(nombre='Centro', territorio='Centro')
    d['cargo'] = Cargo.objects.create(nombre='Asistente social', fecha_inicio=hoy - timedelta(days=365), fecha_termino=hoy + timedelta(days=365), estado=True)
    d['item'] = CatalagoItem.objects.create(nombre='Atención a público', estado=True)
    d['item_nuevo'] = CatalagoItem.objects.create(nombre='Visitas a terreno', estado=True)
    d['cargo_item'] = CargoItem.objects.create(id_cargo=d['cargo'], id_item=d['item'], ponderacion=50, estado=True)
    d['cargo_item_nuevo'] = CargoItem.objects.create(id_cargo=d['cargo'], id_item=d['item_nuevo'], ponderacion=50, estado=True)

    d['vigente'] = periodo('Período vigente', hoy - timedelta(days=30), hoy + timedelta(days=60))
    d['vencido'] = periodo('Período vencido', hoy - timedelta(days=120), hoy - timedelta(days=60))

    d['profesional'] = usuario('profesional@prueba.cl', 'Profesional', 'Ana', d['delegacion'], d['cargo'], '11111111-1')
    d['delegado'] = usuario('delegado@prueba.cl', 'Delegado', 'Bruno', d['delegacion'], d['cargo'], '22222222-2')
    d['coordinador'] = usuario('coordinador@prueba.cl', 'Coordinador', 'Carla', d['otra_delegacion'], d['cargo'], '33333333-3')
    d['administrador'] = usuario('administrador@prueba.cl', 'Administrador', 'Diego', d['otra_delegacion'], d['cargo'], '44444444-4')

    datos_meta = dict(valor_objetivo=10, unidad='atenciones', ponderador=100, id_cargo_item=d['cargo_item'], estado=True, version=1)
    d['meta'] = Meta.objects.create(id_periodo=d['vigente'], fecha_inicio=d['vigente'].fecha_inicio,
                                    fecha_termino=d['vigente'].fecha_termino, **datos_meta)
    d['meta_vencida'] = Meta.objects.create(id_periodo=d['vencido'], fecha_inicio=d['vencido'].fecha_inicio,
                                            fecha_termino=d['vencido'].fecha_termino, **datos_meta)
    for meta in (d['meta'], d['meta_vencida']):
        Indicador.objects.create(avance=0, cumplimiento=0, ponderacion=100, ajuste=0, meta_id_meta=meta,
                                 id_funcionario=d['profesional'])

    d['organizacion'] = OrganizacionComunitaria.objects.create(nombre='Junta de Vecinos La Pampa', id_delegacion=d['delegacion'])
    d['actividad'] = crear(Actividad, id_profesional=d['profesional'], id_meta=d['meta'], id_organizacion=d['organizacion'],
                           solicitud_problema='Solicitud de luminaria', accion='Se gestionó la reparación',
                           codigo_unico='ACT-PRUEBA-001', en_tubo=True, fecha_finalizacion=hoy)
    d['compromiso'] = Compromiso.objects.create(territorio='La Pampa', fecha_registro=hoy, fecha_comprometida=hoy + timedelta(days=10),
                                                id_funcionario=d['profesional'], id_actividad=d['actividad'],
                                                organizacion=d['organizacion'])
    return d


def evidencia_pendiente(d, archivo):
    return Evidencia.objects.create(archivo_foto=archivo, fecha=date.today(), id_actividad=d['actividad'], estado=True)
