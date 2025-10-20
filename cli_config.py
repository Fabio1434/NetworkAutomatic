#!/usr/bin/env python3
"""
Module de configuration CLI avancé
Interface de configuration interactive pour les équipements réseau
"""

import logging
import re
import time
from typing import Dict, List, Optional, Any, Tuple
from datetime import datetime
import json
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

import yaml
from netmiko import ConnectHandler
from netmiko.exceptions import NetmikoTimeoutException, NetmikoAuthenticationException
from jinja2 import Template

# Configuration du logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class NetworkCLIManager:
    """Gestionnaire CLI avancé pour configuration des équipements réseau"""
    
    def __init__(self, config_file: str = "devices.yaml"):
        """
        Initialise le gestionnaire CLI
        
        Args:
            config_file: Fichier de configuration des équipements
        """
        self.config_file = config_file
        self.devices = []
        self.connections = {}
        self.config_templates = {}
        self.command_history = {}
        
        self.load_config()
        self.load_cli_templates()
    
    def load_config(self):
        """Charge la configuration des équipements"""
        try:
            with open(self.config_file, 'r') as f:
                config = yaml.safe_load(f)
                self.devices = config.get('devices', [])
                self.config_templates = config.get('config_templates', {})
                logger.info(f"Configuration CLI chargée: {len(self.devices)} équipements")
        except FileNotFoundError:
            logger.error(f"Fichier de configuration {self.config_file} introuvable")
            self.devices = []
    
    def load_cli_templates(self):
        """Charge les templates CLI spécialisés"""
        self.cli_templates = {
            # Templates Cisco IOS
            'cisco_ios': {
                'interface_config': """
interface {{ interface_name }}
 description {{ description | default('Configured by NetworkAutomationApp') }}
 {% if ip_address %}
 ip address {{ ip_address }} {{ subnet_mask }}
 {% endif %}
 {% if access_vlan %}
 switchport mode access
 switchport access vlan {{ access_vlan }}
 {% endif %}
 {% if trunk_vlans %}
 switchport mode trunk
 switchport trunk allowed vlan {{ trunk_vlans }}
 {% endif %}
 {% if shutdown %}
 shutdown
 {% else %}
 no shutdown
 {% endif %}
""",
                'vlan_config': """
vlan {{ vlan_id }}
 name {{ vlan_name | default('VLAN_' + vlan_id) }}
 {% if vlan_description %}
 description {{ vlan_description }}
 {% endif %}
""",
                'routing_config': """
router {{ routing_protocol }}
 {% if router_id %}
 router-id {{ router_id }}
 {% endif %}
 {% for network in networks %}
 network {{ network.network }} {{ network.wildcard }} area {{ network.area | default('0') }}
 {% endfor %}
 {% if passive_interfaces %}
 {% for interface in passive_interfaces %}
 passive-interface {{ interface }}
 {% endfor %}
 {% endif %}
""",
                'acl_config': """
{% if acl_type == 'standard' %}
access-list {{ acl_number }} {{ action }} {{ source }}
{% elif acl_type == 'extended' %}
access-list {{ acl_number }} {{ action }} {{ protocol }} {{ source }} {{ destination }} {{ port | default('') }}
{% endif %}
""",
                'security_config': """
! Configuration de sécurité de base
service password-encryption
security authentication failure rate {{ failure_rate | default('3') }} log
security passwords min-length {{ min_password_length | default('8') }}

! Configuration SSH
crypto key generate rsa modulus {{ ssh_key_size | default('2048') }}
ip ssh version 2
ip ssh time-out {{ ssh_timeout | default('60') }}
ip ssh authentication-retries {{ ssh_retries | default('3') }}

line vty 0 15
 transport input ssh
 login local
 exec-timeout {{ exec_timeout | default('10') }} 0
""",
                'qos_config': """
! Configuration QoS
class-map match-any {{ class_name }}
 {% for match in matches %}
 match {{ match.type }} {{ match.value }}
 {% endfor %}

policy-map {{ policy_name }}
 class {{ class_name }}
  {% if bandwidth %}
  bandwidth {{ bandwidth }}
  {% endif %}
  {% if priority %}
  priority {{ priority }}
  {% endif %}
  {% if shape %}
  shape average {{ shape }}
  {% endif %}
"""
            },
            
            # Templates Juniper
            'juniper': {
                'interface_config': """
set interfaces {{ interface_name }} description "{{ description | default('Configured by NetworkAutomationApp') }}"
{% if ip_address %}
set interfaces {{ interface_name }} unit 0 family inet address {{ ip_address }}/{{ prefix_length }}
{% endif %}
{% if vlan_tagging %}
set interfaces {{ interface_name }} vlan-tagging
{% for vlan in vlans %}
set interfaces {{ interface_name }} unit {{ vlan.unit }} vlan-id {{ vlan.id }}
{% endfor %}
{% endif %}
""",
                'routing_config': """
set protocols {{ routing_protocol }} area {{ area | default('0.0.0.0') }}
{% for interface in interfaces %}
set protocols {{ routing_protocol }} area {{ area | default('0.0.0.0') }} interface {{ interface }}
{% endfor %}
{% if router_id %}
set routing-options router-id {{ router_id }}
{% endif %}
""",
                'security_config': """
set system login user {{ username }} class {{ user_class | default('super-user') }}
set system login user {{ username }} authentication encrypted-password "{{ encrypted_password }}"
set system services ssh protocol-version v2
set system services ssh connection-limit {{ ssh_connection_limit | default('10') }}
set system services ssh rate-limit {{ ssh_rate_limit | default('5') }}
"""
            },
            
            # Templates pour serveurs Linux
            'linux': {
                'network_config': """
# Configuration réseau - {{ interface_name }}
auto {{ interface_name }}
iface {{ interface_name }} inet static
    address {{ ip_address }}
    netmask {{ netmask }}
    {% if gateway %}
    gateway {{ gateway }}
    {% endif %}
    {% if dns_servers %}
    dns-nameservers {{ dns_servers | join(' ') }}
    {% endif %}
""",
                'firewall_config': """
# Configuration iptables
{% for rule in rules %}
iptables {{ rule.action }} {{ rule.chain }} {{ rule.options }}
{% endfor %}

# Sauvegarde des règles
iptables-save > /etc/iptables/rules.v4
""",
                'service_config': """
# Configuration du service {{ service_name }}
systemctl enable {{ service_name }}
systemctl start {{ service_name }}

{% if config_file %}
# Configuration du fichier {{ config_file }}
cat > {{ config_file }} << EOF
{{ config_content }}
EOF
{% endif %}
"""
            }
        }
    
    def connect_device(self, device_config: Dict) -> Optional[ConnectHandler]:
        """
        Établit une connexion CLI à un équipement
        
        Args:
            device_config: Configuration de l'équipement
            
        Returns:
            Connexion Netmiko ou None
        """
        device_name = device_config.get('name', device_config.get('hostname'))
        
        try:
            # Paramètres de connexion adaptés
            connection_params = {
                'device_type': device_config.get('device_type', 'cisco_ios'),
                'host': device_config['hostname'],
                'username': device_config['username'],
                'password': device_config['password'],
                'timeout': device_config.get('timeout', 30),
                'global_delay_factor': device_config.get('global_delay_factor', 2),
                'fast_cli': device_config.get('fast_cli', False)
            }
            
            # Ajout du port si spécifié
            if 'port' in device_config:
                connection_params['port'] = device_config['port']
            
            # Mot de passe enable pour Cisco
            if 'enable_password' in device_config:
                connection_params['secret'] = device_config['enable_password']
            
            # Options avancées
            if 'optional_args' in device_config:
                connection_params.update(device_config['optional_args'])
            
            connection = ConnectHandler(**connection_params)
            
            # Passage en mode enable si nécessaire
            if hasattr(connection, 'enable') and 'enable_password' in device_config:
                connection.enable()
            
            self.connections[device_name] = {
                'connection': connection,
                'config': device_config,
                'connected_at': datetime.now(),
                'last_command': None
            }
            
            logger.info(f"Connexion CLI établie: {device_name}")
            return connection
            
        except (NetmikoTimeoutException, NetmikoAuthenticationException) as e:
            logger.error(f"Erreur connexion CLI {device_name}: {e}")
            return None
        except Exception as e:
            logger.error(f"Erreur inattendue connexion CLI {device_name}: {e}")
            return None
    
    def disconnect_device(self, device_name: str):
        """
        Ferme la connexion CLI d'un équipement
        
        Args:
            device_name: Nom de l'équipement
        """
        if device_name in self.connections:
            try:
                self.connections[device_name]['connection'].disconnect()
                del self.connections[device_name]
                logger.info(f"Connexion CLI fermée: {device_name}")
            except Exception as e:
                logger.error(f"Erreur fermeture connexion CLI {device_name}: {e}")
    
    def execute_command(self, device_name: str, command: str, 
                       expect_string: str = None, delay_factor: int = 1) -> str:
        """
        Exécute une commande sur un équipement
        
        Args:
            device_name: Nom de l'équipement
            command: Commande à exécuter
            expect_string: String d'attente (optionnel)
            delay_factor: Facteur de délai
            
        Returns:
            Sortie de la commande
        """
        if device_name not in self.connections:
            logger.error(f"Équipement {device_name} non connecté")
            return ""
        
        try:
            connection = self.connections[device_name]['connection']
            
            # Exécution de la commande
            if expect_string:
                output = connection.send_command(command, expect_string=expect_string,
                                               delay_factor=delay_factor)
            else:
                output = connection.send_command(command, delay_factor=delay_factor)
            
            # Historique des commandes
            if device_name not in self.command_history:
                self.command_history[device_name] = []
            
            self.command_history[device_name].append({
                'command': command,
                'timestamp': datetime.now(),
                'output_length': len(output),
                'success': True
            })
            
            self.connections[device_name]['last_command'] = command
            
            logger.info(f"Commande exécutée sur {device_name}: {command[:50]}...")
            return output
            
        except Exception as e:
            logger.error(f"Erreur exécution commande sur {device_name}: {e}")
            
            # Historique d'erreur
            if device_name not in self.command_history:
                self.command_history[device_name] = []
            
            self.command_history[device_name].append({
                'command': command,
                'timestamp': datetime.now(),
                'error': str(e),
                'success': False
            })
            
            return ""
    
    def execute_config_commands(self, device_name: str, commands: List[str], 
                              exit_config: bool = True) -> Dict[str, Any]:
        """
        Exécute une liste de commandes de configuration
        
        Args:
            device_name: Nom de l'équipement
            commands: Liste des commandes
            exit_config: Sortir du mode config après
            
        Returns:
            Résultats de l'exécution
        """
        if device_name not in self.connections:
            return {'error': f'Équipement {device_name} non connecté'}
        
        try:
            connection = self.connections[device_name]['connection']
            device_config = self.connections[device_name]['config']
            device_type = device_config.get('device_type', 'cisco_ios')
            
            results = {
                'device_name': device_name,
                'commands_executed': [],
                'commands_failed': [],
                'total_commands': len(commands),
                'success': False,
                'output': ''
            }
            
            # Passage en mode configuration
            if device_type.startswith('cisco'):
                connection.send_command('configure terminal')
            elif device_type.startswith('juniper'):
                connection.send_command('configure')
            elif device_type == 'linux':
                # Pour Linux, pas de mode config spécifique
                pass
            
            full_output = []
            
            # Exécution des commandes
            for command in commands:
                try:
                    if device_type == 'linux':
                        # Pour Linux, utiliser sudo si nécessaire
                        if command.startswith(('iptables', 'systemctl', 'service')):
                            command = f"sudo {command}"
                    
                    output = connection.send_command(command, delay_factor=2)
                    full_output.append(f"# {command}\n{output}")
                    results['commands_executed'].append(command)
                    
                    # Vérification d'erreurs spécifiques par plateforme
                    if self.check_command_error(output, device_type):
                        results['commands_failed'].append({
                            'command': command,
                            'error': output
                        })
                    
                except Exception as e:
                    error_msg = str(e)
                    full_output.append(f"# {command}\nERROR: {error_msg}")
                    results['commands_failed'].append({
                        'command': command,
                        'error': error_msg
                    })
            
            # Sortie du mode configuration
            if exit_config:
                if device_type.startswith('cisco'):
                    connection.send_command('end')
                elif device_type.startswith('juniper'):
                    connection.send_command('commit and-quit')
                
            results['output'] = '\n'.join(full_output)
            results['success'] = len(results['commands_failed']) == 0
            
            logger.info(f"Configuration exécutée sur {device_name}: "
                       f"{len(results['commands_executed'])}/{results['total_commands']} succès")
            
            return results
            
        except Exception as e:
            logger.error(f"Erreur configuration {device_name}: {e}")
            return {'error': str(e), 'device_name': device_name}
    
    def check_command_error(self, output: str, device_type: str) -> bool:
        """
        Vérifie si la sortie d'une commande contient des erreurs
        
        Args:
            output: Sortie de la commande
            device_type: Type d'équipement
            
        Returns:
            True si erreur détectée
        """
        error_patterns = {
            'cisco_ios': [
                r'% Invalid',
                r'% Incomplete',
                r'% Unknown',
                r'% Ambiguous',
                r'Error:'
            ],
            'juniper': [
                r'error:',
                r'syntax error',
                r'unknown command',
                r'invalid'
            ],
            'linux': [
                r'command not found',
                r'permission denied',
                r'no such file',
                r'error:'
            ]
        }
        
        patterns = error_patterns.get(device_type, error_patterns['cisco_ios'])
        
        for pattern in patterns:
            if re.search(pattern, output, re.IGNORECASE):
                return True
        
        return False
    
    def apply_template_config(self, device_name: str, template_name: str, 
                            template_vars: Dict = None) -> Dict[str, Any]:
        """
        Applique un template de configuration
        
        Args:
            device_name: Nom de l'équipement
            template_name: Nom du template
            template_vars: Variables pour le template
            
        Returns:
            Résultats de l'application
        """
        if device_name not in self.connections:
            return {'error': f'Équipement {device_name} non connecté'}
        
        device_config = self.connections[device_name]['config']
        device_type = device_config.get('device_type', 'cisco_ios')
        
        # Récupération du template
        platform_templates = self.cli_templates.get(device_type, {})
        if template_name not in platform_templates:
            return {'error': f'Template {template_name} non trouvé pour {device_type}'}
        
        template_content = platform_templates[template_name]
        
        try:
            # Variables par défaut
            default_vars = {
                'device_name': device_name,
                'hostname': device_config.get('hostname'),
                'device_type': device_type,
                'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            }
            
            if template_vars:
                default_vars.update(template_vars)
            
            # Rendu du template
            template = Template(template_content)
            rendered_config = template.render(**default_vars)
            
            # Nettoyage des lignes vides multiples
            lines = [line.rstrip() for line in rendered_config.split('\n')]
            lines = [line for line in lines if line.strip() or not lines]
            config_commands = [line for line in lines if line.strip()]
            
            # Application de la configuration
            result = self.execute_config_commands(device_name, config_commands)
            result['template_name'] = template_name
            result['template_vars'] = template_vars
            result['rendered_config'] = rendered_config
            
            logger.info(f"Template {template_name} appliqué sur {device_name}")
            return result
            
        except Exception as e:
            logger.error(f"Erreur application template {template_name} sur {device_name}: {e}")
            return {'error': str(e), 'template_name': template_name}
    
    def backup_configuration(self, device_name: str) -> Dict[str, Any]:
        """
        Sauvegarde la configuration d'un équipement
        
        Args:
            device_name: Nom de l'équipement
            
        Returns:
            Informations de sauvegarde
        """
        if device_name not in self.connections:
            return {'error': f'Équipement {device_name} non connecté'}
        
        device_config = self.connections[device_name]['config']
        device_type = device_config.get('device_type', 'cisco_ios')
        
        try:
            # Commandes de sauvegarde selon le type
            if device_type.startswith('cisco'):
                running_config = self.execute_command(device_name, 'show running-config')
                startup_config = self.execute_command(device_name, 'show startup-config')
            elif device_type.startswith('juniper'):
                running_config = self.execute_command(device_name, 'show configuration')
                startup_config = running_config  # Junos n'a pas de startup distincte
            elif device_type == 'linux':
                # Pour Linux, sauvegarde des fichiers de config importants
                running_config = self.execute_command(device_name, 'cat /etc/network/interfaces')
                startup_config = running_config
            else:
                running_config = self.execute_command(device_name, 'show running-config')
                startup_config = running_config
            
            # Nom du fichier de sauvegarde
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            backup_filename = f"backup_{device_name}_{timestamp}.txt"
            
            # Sauvegarde dans le répertoire backups
            import os
            os.makedirs('backups', exist_ok=True)
            backup_path = os.path.join('backups', backup_filename)
            
            with open(backup_path, 'w') as f:
                f.write(f"# Backup of {device_name} - {datetime.now()}\n")
                f.write(f"# Device Type: {device_type}\n")
                f.write(f"# Host: {device_config.get('hostname')}\n\n")
                f.write("# RUNNING CONFIGURATION\n")
                f.write("=" * 50 + "\n")
                f.write(running_config)
                f.write("\n\n# STARTUP CONFIGURATION\n")
                f.write("=" * 50 + "\n")
                f.write(startup_config)
            
            result = {
                'device_name': device_name,
                'backup_file': backup_path,
                'backup_size': len(running_config) + len(startup_config),
                'timestamp': datetime.now().isoformat(),
                'success': True
            }
            
            logger.info(f"Configuration sauvegardée: {device_name} -> {backup_path}")
            return result
            
        except Exception as e:
            logger.error(f"Erreur sauvegarde configuration {device_name}: {e}")
            return {'error': str(e), 'device_name': device_name, 'success': False}
    
    def interactive_cli_session(self, device_name: str):
        """
        Lance une session CLI interactive
        
        Args:
            device_name: Nom de l'équipement
        """
        if device_name not in self.connections:
            print(f"Equipement {device_name} non connecte")
            return
        
        connection = self.connections[device_name]['connection']
        device_config = self.connections[device_name]['config']
        
        print(f"\nSession CLI interactive - {device_name}")
        print(f"Type: {device_config.get('device_type')}")
        print(f"Host: {device_config.get('hostname')}")
        print("Tapez 'exit' pour quitter, 'help' pour l'aide\n")
        
        try:
            while True:
                # Prompt interactif
                prompt = f"{device_name}# "
                command = input(prompt).strip()
                
                if command.lower() in ['exit', 'quit', 'q']:
                    break
                elif command.lower() == 'help':
                    self.show_cli_help()
                    continue
                elif command.lower() == 'history':
                    self.show_command_history(device_name)
                    continue
                elif command == '':
                    continue
                
                # Exécution de la commande
                try:
                    output = self.execute_command(device_name, command)
                    if output:
                        print(output)
                    else:
                        print("Aucune sortie ou erreur")
                except Exception as e:
                    print(f"Erreur: {e}")
        
        except KeyboardInterrupt:
            print(f"\n🛑 Session interrompue")
        except Exception as e:
            print(f"\nErreur session CLI: {e}")
        
        print(f"👋 Session CLI terminée - {device_name}")
    
    def show_cli_help(self):
        """Affiche l'aide de la session CLI"""
        help_text = """
COMMANDES SPECIALES CLI:
  exit, quit, q     - Quitter la session
  help             - Afficher cette aide
  history          - Historique des commandes
  
CONSEILS:
  • Utilisez les commandes natives de l'équipement
  • Tapez des commandes complètes pour éviter les erreurs
  • La session respecte le mode actuel de l'équipement
        """
        print(help_text)
    
    def show_command_history(self, device_name: str):
        """Affiche l'historique des commandes"""
        if device_name not in self.command_history:
            print("📝 Aucune commande dans l'historique")
            return
        
        print(f"\n📝 Historique des commandes - {device_name}:")
        print("-" * 60)
        
        for i, cmd_info in enumerate(self.command_history[device_name][-10:], 1):
            status = "OK" if cmd_info['success'] else "ERREUR"
            timestamp = cmd_info['timestamp'].strftime('%H:%M:%S')
            command = cmd_info['command'][:40] + "..." if len(cmd_info['command']) > 40 else cmd_info['command']
            print(f"{i:2d}. {status} [{timestamp}] {command}")
        
        print("-" * 60)
    
    def bulk_configuration(self, device_names: List[str], commands: List[str], 
                          max_workers: int = 5) -> Dict[str, Any]:
        """
        Configuration en masse sur plusieurs équipements
        
        Args:
            device_names: Liste des équipements
            commands: Liste des commandes
            max_workers: Nombre de workers parallèles
            
        Returns:
            Résultats par équipement
        """
        results = {}
        
        def configure_device(device_name):
            try:
                return self.execute_config_commands(device_name, commands)
            except Exception as e:
                return {'error': str(e), 'device_name': device_name}
        
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            # Soumission des tâches
            future_to_device = {
                executor.submit(configure_device, device_name): device_name 
                for device_name in device_names 
                if device_name in self.connections
            }
            
            # Collecte des résultats
            for future in as_completed(future_to_device):
                device_name = future_to_device[future]
                try:
                    result = future.result()
                    results[device_name] = result
                except Exception as e:
                    results[device_name] = {'error': str(e), 'device_name': device_name}
        
        logger.info(f"Configuration en masse terminée: {len(results)} équipements")
        return results
    
    def get_cli_statistics(self) -> Dict:
        """
        Récupère les statistiques CLI
        
        Returns:
            Statistiques d'utilisation
        """
        stats = {
            'total_devices': len(self.devices),
            'connected_devices': len(self.connections),
            'total_commands_executed': 0,
            'successful_commands': 0,
            'failed_commands': 0,
            'device_statistics': {},
            'command_history_size': 0
        }
        
        for device_name, history in self.command_history.items():
            device_stats = {
                'total_commands': len(history),
                'successful_commands': sum(1 for cmd in history if cmd['success']),
                'failed_commands': sum(1 for cmd in history if not cmd['success']),
                'last_command_time': history[-1]['timestamp'].isoformat() if history else None
            }
            
            stats['device_statistics'][device_name] = device_stats
            stats['total_commands_executed'] += device_stats['total_commands']
            stats['successful_commands'] += device_stats['successful_commands']
            stats['failed_commands'] += device_stats['failed_commands']
        
        stats['command_history_size'] = sum(len(h) for h in self.command_history.values())
        
        return stats


def create_cli_manager(config_file: str = "devices.yaml") -> NetworkCLIManager:
    """
    Fonction utilitaire pour créer un gestionnaire CLI
    
    Args:
        config_file: Fichier de configuration
        
    Returns:
        Instance du gestionnaire CLI
    """
    return NetworkCLIManager(config_file)


if __name__ == "__main__":
    # Test du module
    print("=== TEST MODULE CLI CONFIGURATION ===")
    
    cli_manager = create_cli_manager()
    
    print(f"Gestionnaire CLI initialise")
    print(f"Equipements configures: {len(cli_manager.devices)}")
    print(f"Templates CLI disponibles: {list(cli_manager.cli_templates.keys())}")
    
    # Affichage des templates disponibles
    for platform, templates in cli_manager.cli_templates.items():
        print(f"\n📋 Templates {platform}:")
        for template_name in templates.keys():
            print(f"   • {template_name}")
    
    # Statistiques
    stats = cli_manager.get_cli_statistics()
    print(f"\nStatistiques CLI:")
    print(f"   • Équipements connectés: {stats['connected_devices']}/{stats['total_devices']}")
    print(f"   • Commandes exécutées: {stats['total_commands_executed']}")
    print(f"   • Succès/Échecs: {stats['successful_commands']}/{stats['failed_commands']}")

