#!/usr/bin/env python3
"""
Script de démarrage pour l'application web NetworkAutomationApp
"""

import os
import sys
import time
import logging
import webbrowser
from pathlib import Path

# Configuration du logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

def check_dependencies():
    """Vérifie que toutes les dépendances sont installées"""
    required_packages = [
        'flask', 'yaml', 'requests', 'plotly', 'pandas', 
        'numpy', 'matplotlib', 'networkx', 'jinja2'
    ]
    
    missing_packages = []
    
    for package in required_packages:
        try:
            __import__(package)
        except ImportError:
            missing_packages.append(package)
    
    if missing_packages:
        logger.error(f"Packages manquants: {', '.join(missing_packages)}")
        logger.info("Installez-les avec: pip install -r requirements.txt")
        return False
    
    logger.info("Toutes les dependances sont installees")
    return True

def check_configuration():
    """Vérifie la configuration de base"""
    config_files = ['devices.yaml', 'telecom_devices.yaml']
    
    for config_file in config_files:
        if not os.path.exists(config_file):
            logger.warning(f"Fichier de configuration manquant: {config_file}")
            
            # Création d'un fichier de base si devices.yaml n'existe pas
            if config_file == 'devices.yaml':
                create_sample_devices_config()
    
    return True

def create_sample_devices_config():
    """Crée un fichier devices.yaml d'exemple"""
    sample_config = """# Configuration des équipements réseau
devices:
  - name: "Router-Core"
    hostname: "192.168.1.1"
    username: "admin"
    password: "admin"
    vendor: "cisco"
    role: "router"
    location: "Datacenter"
    port: 22
    description: "Routeur principal du réseau"
    
  - name: "Switch-L3"
    hostname: "192.168.1.2"
    username: "admin"
    password: "admin"
    vendor: "cisco"
    role: "switch"
    location: "Datacenter"
    port: 22
    description: "Switch de niveau 3"
    
  - name: "Server-Web"
    hostname: "192.168.1.10"
    username: "root"
    password: "password"
    vendor: "dell"
    role: "server"
    location: "Datacenter"
    port: 22
    description: "Serveur web principal"

# Configuration GNS3 (optionnelle)
gns3_config:
  host: "127.0.0.1"
  port: 3080
  user: ""
  password: ""

# Configuration SNMP
snmp_config:
  community: "public"
  version: "2c"
  port: 161
"""
    
    try:
        with open('devices.yaml', 'w', encoding='utf-8') as f:
            f.write(sample_config)
        logger.info("Fichier devices.yaml d'exemple cree")
    except Exception as e:
        logger.error(f"Erreur creation devices.yaml: {e}")

def create_directories():
    """Crée les répertoires nécessaires"""
    directories = [
        'static/topologies',
        'static/reports',
        'static/css',
        'static/js',
        'uploads',
        'logs',
        'exports'
    ]
    
    for directory in directories:
        Path(directory).mkdir(parents=True, exist_ok=True)
    
    logger.info("Repertoires crees")

def open_browser(url):
    """Ouvre le navigateur après un délai"""
    time.sleep(2)  # Attendre que le serveur démarre
    try:
        webbrowser.open(url)
        logger.info(f"Navigateur ouvert sur {url}")
    except Exception as e:
        logger.warning(f"Impossible d'ouvrir le navigateur: {e}")

def main():
    """Fonction principale"""
    print("GERESFA (Gestion Reseau by Fabio) - Application Web")
    print("=" * 60)
    
    # Vérifications préalables
    logger.info("Verification des prerequis...")
    
    if not check_dependencies():
        sys.exit(1)
    
    check_configuration()
    create_directories()
    
    # Import et démarrage de l'application Flask
    try:
        logger.info("Demarrage de l'application web...")
        
        # Import de l'application
        from web_app import app
        
        # Configuration
        app.config['DEBUG'] = True
        app.config['HOST'] = '0.0.0.0'
        app.config['PORT'] = 5000
        
        # URL de l'application
        url = f"http://127.0.0.1:{app.config['PORT']}"
        
        print("\n" + "="*60)
        print("APPLICATION WEB DEMARREE AVEC SUCCES!")
        print("="*60)
        print(f"URL locale:      {url}")
        print(f"URL reseau:      http://0.0.0.0:{app.config['PORT']}")
        print("="*60)
        print("\nFONCTIONNALITES DISPONIBLES:")
        print("   - Tableau de bord interactif")
        print("   - Gestion des equipements")
        print("   - Decouverte reseau automatique")
        print("   - Monitoring en temps reel")
        print("   - Visualisation de topologie")
        print("   - Configuration CLI avancee")
        print("   - Templates d'equipements")
        print("   - Integration GNS3")
        print("   - Generation de rapports")
        print("\nCONSEILS D'UTILISATION:")
        print("   - Configurez vos equipements dans le fichier devices.yaml")
        print("   - Lancez une decouverte reseau pour commencer")
        print("   - Utilisez le monitoring pour surveiller vos equipements")
        print("   - Generez des topologies pour visualiser votre reseau")
        print("\nSECURITE:")
        print("   - Changez les mots de passe par defaut")
        print("   - Utilisez HTTPS en production")
        print("   - Limitez l'acces reseau si necessaire")
        print("\nAppuyez sur Ctrl+C pour arreter l'application")
        print("="*60)
        
        # Ouverture automatique du navigateur
        import threading
        browser_thread = threading.Thread(target=open_browser, args=(url,))
        browser_thread.daemon = True
        browser_thread.start()
        
        # Démarrage du serveur Flask
        app.run(
            host=app.config['HOST'],
            port=app.config['PORT'],
            debug=app.config['DEBUG'],
            use_reloader=False  # Évite les problèmes avec les threads
        )
        
    except KeyboardInterrupt:
        print("\n\nArret de l'application demande par l'utilisateur")
        logger.info("Application arretee proprement")
        
    except ImportError as e:
        logger.error(f"Erreur d'import: {e}")
        logger.info("Verifiez que tous les modules sont installes")
        sys.exit(1)
        
    except Exception as e:
        logger.error(f"Erreur lors du demarrage: {e}")
        sys.exit(1)

if __name__ == '__main__':
    main()
