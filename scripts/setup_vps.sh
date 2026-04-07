#!/usr/bin/env bash
set -e

echo "=== Polymarket GBM Bot - VPS Setup ==="

echo "Updating packages..."
apt-get update && apt-get upgrade -y

echo "Installing Python 3.12..."
apt-get install -y python3.12 python3.12-venv python3-pip git build-essential

echo "Creating bot user..."
useradd -m -s /bin/bash polybot || echo "User polybot already exists"

echo "Cloning repository..."
mkdir -p /opt
git clone https://github.com/your-repo/polymarket-gbm-bot.git /opt/polymarket-gbm-bot || echo "Repo already cloned"
cd /opt/polymarket-gbm-bot

echo "Creating virtual environment..."
python3.12 -m venv venv
source venv/bin/activate

echo "Installing dependencies..."
pip install -r requirements.txt

echo "Setting up .env file..."
if [ ! -f .env ]; then
    cp .env.example .env
    echo "Please edit .env with your actual credentials"
fi

echo "Setting file permissions..."
chmod 600 .env
chown -R polybot:polybot /opt/polymarket-gbm-bot

echo "Installing systemd service..."
cp polymarket-bot.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable polymarket-bot

echo "Configuring firewall..."
ufw default deny incoming
ufw default allow outgoing
ufw allow ssh
ufw --force enable

echo "=== Setup Complete ==="
echo "Next steps:"
echo "1. Edit /opt/polymarket-gbm-bot/.env with your credentials"
echo "2. Run: sudo systemctl start polymarket-bot"
echo "3. Check status: sudo systemctl status polymarket-bot"
