import re

from rest_framework import serializers

from administracionApp.models import Vecino


def formatear_rut(valor):
    """Valida el RUT con el dígito verificador (módulo 11) y lo devuelve con el formato del SGR: 12.345.678-9."""
    limpio = (valor or '').replace('.', '').replace('-', '').replace(' ', '').upper()
    if not re.fullmatch(r'\d{7,8}[0-9K]', limpio):
        raise serializers.ValidationError('Formato de RUT inválido. Ejemplo: 12.345.678-9.')
    cuerpo, dv = limpio[:-1], limpio[-1]
    suma, factor = 0, 2
    for digito in reversed(cuerpo):
        suma += int(digito) * factor
        factor = factor + 1 if factor < 7 else 2
    esperado = {11: '0', 10: 'K'}.get(11 - suma % 11, str(11 - suma % 11))
    if dv != esperado:
        raise serializers.ValidationError('El RUT no es válido: el dígito verificador no corresponde.')
    return f'{int(cuerpo):,}'.replace(',', '.') + f'-{dv}'


def enmascarar_rut(rut):
    """Deja visibles solo los últimos tres dígitos y el verificador: **.***.678-9."""
    if not rut or '-' not in rut:
        return None
    cuerpo, dv = rut.rsplit('-', 1)
    digitos = cuerpo.replace('.', '')
    return f'**.***.{digitos[-3:]}-{dv}'


class VecinoCompletoSerializer(serializers.ModelSerializer):
    """Vista del Administrador: incluye los datos personales y de contacto."""

    class Meta:
        model = Vecino
        fields = ['id_vecino', 'rut', 'nombres', 'apellido_paterno', 'apellido_materno', 'telefono', 'correo', 'estado']


class VecinoPublicoSerializer(serializers.ModelSerializer):
    """Vista de los demás perfiles: sin teléfono ni correo y con el RUT enmascarado."""

    rut = serializers.SerializerMethodField(help_text='RUT enmascarado; solo el Administrador ve el RUT completo.')

    class Meta:
        model = Vecino
        fields = ['id_vecino', 'rut', 'nombres', 'apellido_paterno', 'apellido_materno', 'estado']

    def get_rut(self, vecino) -> str:
        return enmascarar_rut(vecino.rut)


class VecinoEscrituraSerializer(serializers.ModelSerializer):
    """Datos que se aceptan al registrar o modificar un vecino. El estado solo cambia con DELETE."""

    rut = serializers.CharField(
        max_length=12,
        help_text='RUT con dígito verificador. Se acepta con o sin puntos y se guarda como 12.345.678-9.',
    )
    nombres = serializers.CharField(max_length=150, help_text='Nombres del vecino.')
    apellido_paterno = serializers.CharField(max_length=60)
    apellido_materno = serializers.CharField(max_length=60, required=False, allow_blank=True, allow_null=True)
    telefono = serializers.CharField(
        max_length=45, required=False, allow_blank=True, allow_null=True,
        help_text='Teléfono de contacto, por ejemplo +56912345678.',
    )
    correo = serializers.EmailField(max_length=150, help_text='Correo de contacto; no puede repetirse entre vecinos.')

    class Meta:
        model = Vecino
        fields = ['rut', 'nombres', 'apellido_paterno', 'apellido_materno', 'telefono', 'correo']

    def validate_rut(self, valor):
        rut = formatear_rut(valor)
        existentes = Vecino.objects.filter(rut=rut)
        if self.instance is not None:
            existentes = existentes.exclude(pk=self.instance.pk)
        if existentes.exists():
            raise serializers.ValidationError('Ya existe un vecino registrado con este RUT.')
        return rut

    def validate_nombres(self, valor):
        return self._texto(valor, 'nombres')

    def validate_apellido_paterno(self, valor):
        return self._texto(valor, 'apellido paterno')

    def validate_apellido_materno(self, valor):
        return (valor or '').strip() or None

    def validate_telefono(self, valor):
        telefono = re.sub(r'[\s()-]', '', valor or '')
        if not telefono:
            return None
        if not re.fullmatch(r'\+?\d{8,12}', telefono):
            raise serializers.ValidationError('Teléfono inválido. Use solo dígitos y un + opcional, por ejemplo +56912345678.')
        return telefono

    def validate_correo(self, valor):
        correo = valor.strip().lower()
        existentes = Vecino.objects.filter(correo__iexact=correo)
        if self.instance is not None:
            existentes = existentes.exclude(pk=self.instance.pk)
        if existentes.exists():
            raise serializers.ValidationError('Este correo ya está en uso por otro vecino.')
        return correo

    @staticmethod
    def _texto(valor, campo):
        texto = ' '.join((valor or '').split())
        if not texto:
            raise serializers.ValidationError(f'El campo {campo} no puede quedar vacío.')
        return texto
