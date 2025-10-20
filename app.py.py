from flask import Flask, redirect, url_for, session, render_template, request
from authlib.integrations.flask_client import OAuth
from authlib.integrations.requests_client import OAuth2Session
import os
import json 

app = Flask(__name__)
# IMPORTANT: Utilisez une clé secrète forte en production
app.secret_key = 'super-secret-key-pour-feicom-portal' 

# --- Configuration Keycloak MISE À JOUR ---
CLIENT_ID = 'flask-portal'
CLIENT_SECRET = 'Byvo7wYnRrfUjBtDN0cmYbxUHp24DlDw' # Secret client du client 'flask-portal'
KEYCLOAK_SERVER_URL = 'http://192.168.1.177:8080'    # IP de la VM Keycloak
REALM_NAME = 'Test'
METADATA_URL = f'{KEYCLOAK_SERVER_URL}/realms/{REALM_NAME}/.well-known/openid-configuration'
LOGOUT_REDIRECT_URI = 'http://192.168.1.87:5000/' # IP de la machine hôte Flask (Redirection post-logout)

oauth = OAuth(app)
oauth.register(
    name='keycloak',
    client_id=CLIENT_ID,
    client_secret=CLIENT_SECRET,
    server_metadata_url=METADATA_URL,
    client_kwargs={'scope': 'openid profile email'}
)

# --- Route d'Accueil MODIFIÉE pour pointer vers le HOTSPOT ---
@app.route('/', methods=['GET', 'POST'])
def index():
    # La route d'accueil appelle directement la fonction de connexion hotspot.
    # Ceci est utile si MikroTik ne spécifie pas toujours /hotspot.
    # Elle gère à la fois l'affichage du formulaire (GET) et la soumission (POST).
    return hotspot_login() 

# --- Routes OIDC/Keycloak Standard (conservées mais secondaires) ---

@app.route('/oidc-login')
def login():
    # Point d'entrée pour le flux OIDC classique (authentification via l'interface Keycloak)
    nonce = os.urandom(16).hex()
    session['nonce'] = nonce
    redirect_uri = url_for('auth', _external=True)
    return oauth.keycloak.authorize_redirect(redirect_uri, nonce=nonce)

@app.route('/oidc/callback')
def auth():
    token = oauth.keycloak.authorize_access_token()
    nonce = session.pop('nonce', None)
    
    try:
        user = oauth.keycloak.parse_id_token(token, nonce=nonce)
        session['user'] = user
        session['token'] = token
        return redirect(url_for('dashboard'))
    except Exception as e:
        print(f"Erreur de validation du jeton : {e}")
        return "Erreur lors de l'authentification Keycloak.", 400


@app.route('/dashboard')
def dashboard():
    user = session.get('user')
    token = session.get('token')
    if not user:
        # Rediriger vers la page d'accueil (qui est maintenant le hotspot)
        return redirect(url_for('index'))
    return render_template('dashboard.html', user=user, token=token)

@app.route('/logout')
def logout():
    id_token = session.get('token', {}).get('id_token')
    session.clear()
    
    logout_url = (
        f"{KEYCLOAK_SERVER_URL}/realms/{REALM_NAME}/protocol/openid-connect/logout"
        f"?id_token_hint={id_token}"
        f"&post_logout_redirect_uri={LOGOUT_REDIRECT_URI}"
    )
    return redirect(logout_url)

# --- Route Portail Captif (Hotspot Login) ---
# La logique est conservée, mais la route principale peut être laissée en place pour plus de clarté
# si jamais MikroTik utilise l'URL complète /hotspot.
# Sinon, la route '/' suffit.

@app.route('/hotspot', methods=['GET', 'POST'])
def hotspot_login():
    error = None

    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        # Si la requête vient de '/' ou '/hotspot', link-login est récupéré
        link_login = request.args.get('link-login') 

        client = OAuth2Session(
            client_id=CLIENT_ID,
            client_secret=CLIENT_SECRET
        )

        token_url = f'{KEYCLOAK_SERVER_URL}/realms/{REALM_NAME}/protocol/openid-connect/token'
        
        try:
            token = client.fetch_token(
                url=token_url,
                username=username,
                password=password,
                grant_type='password'
            )
            
            # Authentification réussie → redirection vers MikroTik
            if link_login:
                return redirect(link_login)
            else:
                return "Connexion Hotspot réussie (Pas de redirection MikroTik fournie)." 

        except Exception as e:
            response_text = getattr(e, 'response', None) and getattr(e.response, 'text', '')
            try:
                error_data = json.loads(response_text)
                error_description = error_data.get('error_description', 'Erreur inconnue')
                error = f"Identifiants invalides : {error_description}"
            except json.JSONDecodeError:
                error = "Identifiants invalides ou connexion au serveur d'authentification impossible."
            
            return render_template('hotspot_login.html', error=error)

    return render_template('hotspot_login.html')

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)
