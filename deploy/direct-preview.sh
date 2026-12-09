#!/bin/bash
set -eu
ip=${GEO_PUBLIC_IP:?Set GEO_PUBLIC_IP to the verified IPv4 address}
[[ "$ip" =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]] || exit 2
id geodirect >/dev/null 2>&1 || useradd --system --home /srv/geodirect --shell /usr/sbin/nologin geodirect
mkdir -p /srv/geodirect
cd /srv/geodirect
tar xzf /home/ubuntu/direct.tgz
install -d -o geodirect -g geodirect -m 700 data core/output
cat >/etc/systemd/system/geodirect.service <<'UNIT'
[Unit]
Description=GEO direct
After=network.target
[Service]
User=geodirect
WorkingDirectory=/srv/geodirect/backend
ExecStart=/opt/geoenv/bin/uvicorn app:app --host 127.0.0.1 --port 8091
Restart=on-failure
RestartSec=5
PrivateTmp=true
NoNewPrivileges=true
ProtectSystem=strict
ReadWritePaths=/srv/geodirect/data /srv/geodirect/core/output
[Install]
WantedBy=multi-user.target
UNIT
cat >/etc/nginx/sites-available/default <<'NGINX'
limit_req_zone $binary_remote_addr zone=access_geo:10m rate=15r/m;
server {
 listen 80 default_server;
 location /.well-known/acme-challenge/ { root /var/www/html; }
 location / { return 301 https://__GEO_IP__$request_uri; }
}
server {
 listen 443 ssl default_server;
 ssl_certificate /etc/letsencrypt/live/__GEO_IP__/fullchain.pem;
 ssl_certificate_key /etc/letsencrypt/live/__GEO_IP__/privkey.pem;
 root /srv/geodirect/frontend/dist;
 client_max_body_size 40m;
 add_header X-Content-Type-Options nosniff;
 add_header Referrer-Policy no-referrer;
 add_header X-Frame-Options DENY;
 location / { try_files $uri $uri/ /index.html; }
 location ~ ^/api/(auth/login|geo/bind)$ {
   limit_req zone=access_geo burst=10 nodelay;
   proxy_pass http://127.0.0.1:8091;
 }
 location /api/ { proxy_read_timeout 180s; proxy_pass http://127.0.0.1:8091; }
}
NGINX
sed -i "s/__GEO_IP__/$ip/g" /etc/nginx/sites-available/default
echo "30 */6 * * * root /opt/geoenv/bin/certbot renew --quiet --deploy-hook 'systemctl reload nginx' >>/var/log/geo-renew.log 2>&1" >/etc/cron.d/geo-renew
chmod 644 /etc/cron.d/geo-renew
systemctl daemon-reload
systemctl enable geodirect
systemctl restart geodirect
nginx -t && systemctl reload nginx
systemctl is-active cron geodirect nginx
