import time
import requests
import subprocess
import os
import sys

# Configuration
CAMUNDA_URL = "http://localhost:8080/engine-rest/external-task"
WORKER_ID = "python-worker-wsl"

# Configuration de l'environnement pour faire taire Ansible
env_vars = os.environ.copy()
env_vars["ANSIBLE_PYTHON_INTERPRETER"] = "auto_silent"
env_vars["ANSIBLE_LOCALHOST_WARNING"] = "False"
env_vars["ANSIBLE_FORCE_COLOR"] = "true"

# Mapping : Topic Camunda -> Commande Système
TOPIC_COMMANDS = {
    "deploy_firewall":     ["ansible-playbook", "-i", "localhost,", "-c", "local", "playbooks/deploy_firewall.yaml"],
    "deploy_loadbalancer": ["ansible-playbook", "-i", "localhost,", "-c", "local", "playbooks/deploy_loadbalancer.yaml"],
    "deploy_webserver":    ["ansible-playbook", "-i", "localhost,", "-c", "local", "playbooks/deploy_webserver.yaml"],
    "test_network_flow":   ["curl", "-f", "http://localhost:8081"]
}

def fetch_and_lock():
    payload = {
        "workerId": WORKER_ID,
        "maxTasks": 1,
        "usePriority": True,
        "topics": [
            {"topicName": "deploy_firewall", "lockDuration": 10000},
            {"topicName": "deploy_loadbalancer", "lockDuration": 10000},
            {"topicName": "deploy_webserver", "lockDuration": 10000},
            {"topicName": "test_network_flow", "lockDuration": 5000}
        ]
    }
    try:
        response = requests.post(f"{CAMUNDA_URL}/fetchAndLock", json=payload)
        if response.status_code == 200:
            return response.json()
    except Exception as e:
        # On ignore les erreurs de connexion temporaires
        pass
    return []

def complete_task(task_id):
    try:
        requests.post(f"{CAMUNDA_URL}/{task_id}/complete", json={"workerId": WORKER_ID})
        print(f"✅ Tâche {task_id} validée dans Camunda.")
    except:
        print(f"⚠️ Impossible de valider la tâche {task_id}")

def handle_failure(task_id, error_msg):
    try:
        requests.post(f"{CAMUNDA_URL}/{task_id}/failure", json={
            "workerId": WORKER_ID,
            "errorMessage": error_msg,
            "retries": 0,
            "retryTimeout": 0
        })
        print(f"❌ Tâche {task_id} marquée en échec.")
    except:
        print(f"⚠️ Impossible de signaler l'échec pour {task_id}")

def main():
    print("🚀 Worker démarré (Mode Silencieux). En attente de tâches Camunda...")
    while True:
        tasks = fetch_and_lock()
        for task in tasks:
            topic = task['topicName']
            task_id = task['id']
            print(f"\n📥 Reçu tâche : {topic}")
            
            command = TOPIC_COMMANDS.get(topic)
            if command:
                print(f"   ⚙️ Lancement playbook...")
                try:
                    # On capture tout (stdout et stderr)
                    result = subprocess.run(
                        command, 
                        check=True, 
                        capture_output=True, 
                        text=True,
                        env=env_vars
                    )
                    # Si succès, on affiche juste un résumé
                    print(f"   👍 Succès système.")
                    complete_task(task_id)
                except subprocess.CalledProcessError as e:
                    # EN CAS D'ERREUR : On affiche TOUT pour comprendre
                    print(f"   🚨 ERREUR CRITIQUE SUR LA COMMANDE !")
                    print(f"   --- STDOUT (Logs normaux) ---")
                    print(e.stdout)
                    print(f"   --- STDERR (Erreurs) ---")
                    print(e.stderr)
                    
                    # On renvoie l'erreur à Camunda
                    handle_failure(task_id, str(e.stderr) + str(e.stdout))
            else:
                handle_failure(task_id, "Pas de commande")
        
        time.sleep(1)

if __name__ == "__main__":
    main()
