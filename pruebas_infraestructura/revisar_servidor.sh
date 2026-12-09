#!/bin/bash
# Pruebas de infraestructura del SGR. Se ejecuta en el servidor y solo lee: no modifica nada.
# Uso: bash pruebas_infraestructura/revisar_servidor.sh [dominio]
DOMINIO=${1:-34-238-129-191.sslip.io}
PROYECTO=/var/www/proyecto_inte2
OK=0; TOTAL=0

verificar() {
    TOTAL=$((TOTAL + 1))
    if [ "$2" = "0" ]; then OK=$((OK + 1)); echo "OK    $1${3:+ - $3}"; else echo "FALLA $1${3:+ - $3}"; fi
}

echo "== Servicios"
for s in nginx gunicorn mariadb httpd php-fpm; do
    systemctl is-active --quiet $s; verificar "Servicio $s activo" $? "$(systemctl show -p ActiveEnterTimestamp --value $s)"
    systemctl is-enabled --quiet $s; verificar "Servicio $s arranca con el sistema" $?
done

echo "== Base de datos"
cd $PROYECTO && source proyecto_inte2/bin/activate
python manage.py shell -c "from django.db import connection; connection.ensure_connection(); print(connection.mysql_server_info)" >/tmp/bd.txt 2>&1
verificar "Django se conecta a MariaDB" $? "$(tail -1 /tmp/bd.txt)"
python manage.py showmigrations --plan 2>/dev/null | grep -q "\[ \]"; [ $? -ne 0 ]; verificar "Todas las migraciones aplicadas" $?
python manage.py shell -c "
from django.db import connection
with connection.cursor() as c:
    c.execute(\"SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = DATABASE() AND engine <> 'InnoDB'\")
    print(c.fetchone()[0])" 2>/dev/null | grep -qx 0
verificar "Todas las tablas usan InnoDB (claves foráneas)" $?
ss -tln | grep -q "127.0.0.1:3306"; verificar "MariaDB solo escucha en localhost" $?
python manage.py check --deploy >/tmp/deploy.txt 2>&1; grep -q "no issues" /tmp/deploy.txt; verificar "manage.py check --deploy sin advertencias" $?

echo "== Conectividad y disponibilidad"
for ruta in /usuarios/login/ /static/css/estilos.css /api/schema/; do
    r=$(curl -s -o /dev/null -w "%{http_code} %{time_total}" https://$DOMINIO$ruta)
    [ "${r%% *}" = "200" ]; verificar "https://$DOMINIO$ruta responde 200" $? "${r#* }s"
done
[ -S $PROYECTO/gunicorn.sock ]; verificar "Socket de gunicorn presente" $?
r=$(curl -s -o /dev/null -w "%{http_code}" http://$DOMINIO/); [ "$r" = "301" ]; verificar "HTTP redirige a HTTPS" $? "HTTP $r"
fin=$(echo | openssl s_client -servername $DOMINIO -connect $DOMINIO:443 2>/dev/null | openssl x509 -noout -enddate | cut -d= -f2)
dias=$(( ($(date -d "$fin" +%s) - $(date +%s)) / 86400 ))
[ $dias -gt 15 ]; verificar "Certificado HTTPS vigente" $? "vence en $dias días"
systemctl list-timers 2>/dev/null | grep -q certbot || crontab -l 2>/dev/null | grep -q certbot || sudo crontab -l 2>/dev/null | grep -q certbot
verificar "Renovación automática del certificado programada" $?

echo "== Recursos"
uso=$(df / --output=pcent | tail -1 | tr -dc 0-9); [ $uso -lt 80 ]; verificar "Disco bajo 80 %" $? "$uso % usado"
libre=$(free -m | awk '/Mem:/ {print $7}'); [ $libre -gt 150 ]; verificar "Memoria disponible sobre 150 MB" $? "$libre MB"
verificar "Tiempo encendido" 0 "$(uptime -p)"

echo "== Servicios externos y respaldos"
script=$(grep -E "^PHPMAILER_SCRIPT=" $PROYECTO/.env | cut -d= -f2-)
[ -f "$script" ]; verificar "Script de correo (PHPMailer) presente" $?
php -l "$script" >/dev/null 2>&1; verificar "Script de correo sin errores de sintaxis" $?
[ -d /home/ec2-user/respaldos_bd ] && [ -n "$(ls -A /home/ec2-user/respaldos_bd)" ]; verificar "Existen respaldos de la base de datos" $? "$(ls -t /home/ec2-user/respaldos_bd 2>/dev/null | head -1)"
[ -d $PROYECTO/media ]; verificar "Carpeta media presente" $? "$(du -sh $PROYECTO/media | cut -f1)"

echo
echo "Resultado: $OK/$TOTAL verificaciones correctas"
rm -f /tmp/bd.txt /tmp/deploy.txt
