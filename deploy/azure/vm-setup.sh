#!/usr/bin/env bash
# Run once on a fresh Ubuntu 22.04/24.04 Azure VM:  bash vm-setup.sh <git-clone-url>
set -euo pipefail
REPO_URL="${1:?usage: vm-setup.sh <git-clone-url>}"

sudo apt-get update
sudo apt-get install -y ca-certificates curl git
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker "$USER"

# Folders for the app data (on the VM's data disk if you attached one and mounted it at /datadisk, else on the OS disk)
BASE=/datadisk; [ -d "$BASE" ] || BASE=$HOME
mkdir -p "$BASE/lawyerai/data" "$BASE/lawyerai/models" "$BASE/lawyerai/source"

git clone "$REPO_URL" "$HOME/lawyer-ai" || true
cd "$HOME/lawyer-ai"
if [ ! -f .env ]; then
  cp .env.example .env
  sed -i "s|^DATA_DIR=.*|DATA_DIR=$BASE/lawyerai/data|; s|^MODELS_DIR=.*|MODELS_DIR=$BASE/lawyerai/models|; s|^SOURCE_DIR=.*|SOURCE_DIR=$BASE/lawyerai/source|" .env
fi
echo
echo "Done. Next: log out and back in (docker group), then edit ~/lawyer-ai/.env:"
echo "  - change every 'change-me' password (and keep DATABASE_URL / RABBITMQ_URL in step with them)"
echo "  - add CLAUDE_CODE_OAUTH_TOKEN, and SITE_ADDRESS=<your domain> if you have one"
