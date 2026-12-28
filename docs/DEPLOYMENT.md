# Putting EventEase online

EventEase uses SQLite, so it suits one server with modest traffic. Choose one of the two routes below.

- **PythonAnywhere** needs no server of your own.
- **A Linux server** with nginx gives you full control.

## Before either route

| Check | Why |
|---|---|
| A new `DJANGO_SECRET_KEY` on the server | Never reuse the one from your computer |
| `DJANGO_DEBUG=False` | Debug pages reveal your settings |
| No `seed_data` | The sample accounts are for your computer only |
| Do not upload your own `db.sqlite3` | It holds your test accounts |

The server's `.env` file holds its secrets. Keep it off GitHub.

## Route 1: PythonAnywhere

These steps follow PythonAnywhere's help pages. They have **not** been run by the EventEase author,
so expect to check a screen name or two. Free web apps have to be renewed every month, and new free
accounts have no scheduled tasks, so `send_reminders` must be run by hand.

1. Create an account. Below, replace `YOURNAME` with your username.
2. Open a **Bash console** and get the code (from your GitHub repository, or upload the zip and `unzip` it):

   ```bash
   git clone https://github.com/YOUR-USERNAME/eventease.git
   cd eventease
   mkvirtualenv eventease --python=python3.13
   pip install -r requirements.txt
   cp .env.example .env
   python -c "from django.core.management.utils import get_random_secret_key as k; print(k())"
   nano .env
   ```

   If Python 3.13 is not offered, use 3.11 or newer.

3. In `.env`, set:

   ```
   DJANGO_SECRET_KEY=paste-the-new-key
   DJANGO_DEBUG=False
   DJANGO_ALLOWED_HOSTS=YOURNAME.pythonanywhere.com
   DJANGO_CSRF_TRUSTED_ORIGINS=https://YOURNAME.pythonanywhere.com
   DJANGO_BEHIND_PROXY=True
   DJANGO_SECURE_SSL_REDIRECT=False
   ```

   The redirect is off here because PythonAnywhere does it for you (step 7).

4. Prepare the database and files:

   ```bash
   python manage.py migrate
   python manage.py createsuperuser
   python manage.py collectstatic
   ```

5. On the **Web** tab, add a new web app with **Manual configuration** and the same Python version.
   Set **Virtualenv** to `eventease`. Open the **WSGI configuration file** linked there and replace its
   contents with:

   ```python
   import os
   import sys

   path = "/home/YOURNAME/eventease"
   if path not in sys.path:
       sys.path.insert(0, path)

   os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"

   from django.core.wsgi import get_wsgi_application
   application = get_wsgi_application()
   ```

6. Under **Static files**, add:

   | URL | Directory |
   |---|---|
   | `/static/` | `/home/YOURNAME/eventease/staticfiles` |
   | `/media/` | `/home/YOURNAME/eventease/media` |

7. Under **Security**, turn on **Force HTTPS**. Then press **Reload** and open your site.

Password reset emails need real email settings (`DJANGO_EMAIL_...` in `.env`). Check that your account
type allows outgoing email.

## Route 2: Linux server with nginx

The nginx configuration, the server command, the reminder command and the backup command were tested
together on Ubuntu with a test certificate. The service file and the crontab line were not.

You need a domain name pointing at the server, Python 3.11+, nginx and an HTTPS certificate (for
example from Let's Encrypt with `certbot`). On Ubuntu you also need the `python3-venv` package. Put the project in
`/srv/eventease`.

```bash
cd /srv/eventease
python3 -m venv .venv
.venv/bin/pip install -r requirements-prod.txt
cp .env.example .env        # then edit it, see below
.venv/bin/python manage.py migrate
.venv/bin/python manage.py createsuperuser
.venv/bin/python manage.py collectstatic --noinput
```

`.env`:

```
DJANGO_SECRET_KEY=paste-a-new-key
DJANGO_DEBUG=False
DJANGO_ALLOWED_HOSTS=events.example.com
DJANGO_BEHIND_PROXY=True
```

### Application server

Django's `runserver` is for development only. Use waitress, run as a service in
`/etc/systemd/system/eventease.service`:

```ini
[Unit]
Description=EventEase
After=network.target

[Service]
User=www-data
WorkingDirectory=/srv/eventease
ExecStart=/srv/eventease/.venv/bin/waitress-serve --listen=127.0.0.1:8000 --trusted-proxy=127.0.0.1 --trusted-proxy-headers=x-forwarded-proto config.wsgi:application
Restart=always

[Install]
WantedBy=multi-user.target
```

The service user must be able to write the database, its folder and `media/`:

```bash
sudo chown -R www-data:www-data /srv/eventease
sudo chmod 600 /srv/eventease/.env
sudo systemctl enable --now eventease
```

### nginx

`/etc/nginx/sites-available/eventease` (link it into `sites-enabled`, then
`sudo nginx -t && sudo systemctl reload nginx`):

```nginx
# If your server uses IPv6, also add "listen [::]:80;" and "listen [::]:443 ssl;".
server {
    listen 80;
    server_name events.example.com;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl;
    server_name events.example.com;
    ssl_certificate     /etc/letsencrypt/live/events.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/events.example.com/privkey.pem;

    client_max_body_size 5m;

    location /static/ {
        alias /srv/eventease/staticfiles/;
    }

    location /media/ {
        alias /srv/eventease/media/;
        add_header X-Content-Type-Options nosniff;
    }

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

nginx must **set** `X-Real-IP` as shown, because the login limit trusts it when
`DJANGO_BEHIND_PROXY=True`. Waitress must only listen on `127.0.0.1`.

### Daily reminders

```
0 9 * * * cd /srv/eventease && sudo -u www-data .venv/bin/python manage.py send_reminders
```

Put this line in root's crontab (`sudo crontab -e`).

## Backups

Copy the database with SQLite's own backup, which is safe while the site is running:

```bash
python3 -c "import sqlite3; s=sqlite3.connect('db.sqlite3'); d=sqlite3.connect('backup.sqlite3'); s.backup(d); d.close()"
```

Run it in the project folder. Copy `media/` too. Backups hold personal information: store them somewhere private.

## Updating

Back up first, then replace the code.

On PythonAnywhere, run `pip install -r requirements.txt`, `python manage.py migrate` and
`python manage.py collectstatic`, then press **Reload**.

On a Linux server the files belong to `www-data`:

```bash
cd /srv/eventease
sudo .venv/bin/pip install -r requirements-prod.txt
sudo chown -R www-data:www-data /srv/eventease
sudo -u www-data .venv/bin/python manage.py migrate
sudo -u www-data .venv/bin/python manage.py collectstatic --noinput
sudo systemctl restart eventease
```

## After going live

- Run `python manage.py check --deploy`. Two warnings are expected, about
  `SECURE_HSTS_INCLUDE_SUBDOMAINS` and `SECURE_HSTS_PRELOAD`. Both affect your whole domain, so
  they are left for you to decide.
- `DJANGO_HSTS_SECONDS` starts at one hour. Raise it once HTTPS works reliably.
- Test sign-up, booking, a ticket download and camera check-in on a real phone.
