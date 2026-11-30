# Deploy on Azure (one VM, same docker compose as local)

Everything (api, dashboard, Postgres, Redis, RabbitMQ, watcher and all workers) runs on ONE Linux VM, so the shared
`/data` folder works exactly like on your PC. Only ports 80/443 are open to the internet, through Caddy.

## 1. Create the VM (Azure Portal or `az`)
- Ubuntu 24.04 LTS, size **Standard_D4s_v5** (4 vCPU, 16 GB RAM; the OCR + embed workers need ~7 GB), OS disk 128 GB
  (or add a data disk and mount it at `/datadisk`).
- Networking (NSG): allow inbound **80, 443** from anywhere, **22** only from your office IP. Nothing else.
- With `az` (after `az login`):
  ```
  az group create -n lawyerai-rg -l centralindia
  az vm create -g lawyerai-rg -n lawyerai-vm --image Ubuntu2404 --size Standard_D4s_v5 \
      --os-disk-size-gb 128 --admin-username azureuser --generate-ssh-keys --public-ip-sku Standard
  az vm open-port -g lawyerai-rg -n lawyerai-vm --port 80 --priority 1010
  az vm open-port -g lawyerai-rg -n lawyerai-vm --port 443 --priority 1020
  ```
  Port 22 is opened by default; restrict its source to your office IP in the portal (VM -> Networking).
- Optional domain: add an A record `lawyerai.<company>.com` -> the VM public IP, then put it in `.env` as `SITE_ADDRESS`.

## 2. Set up the VM
```
ssh azureuser@<vm-ip>
# create a Personal Access Token in Azure DevOps (Code: Read) and use it in the clone URL
# from your PC: scp deploy/azure/vm-setup.sh azureuser@<vm-ip>:~   then on the VM:
bash vm-setup.sh https://<PAT>@dev.azure.com/dteksoftware/Lawyer%20AI/_git/Lawyer%20AI
```
Log out and in, then edit `~/lawyer-ai/.env` (strong passwords, `CLAUDE_CODE_OAUTH_TOKEN`, `SITE_ADDRESS`).
Check out the branch you want to run: `cd ~/lawyer-ai && git checkout <branch>`.

## 3. Start
```
cd ~/lawyer-ai
docker compose -f docker-compose.yml -f deploy/azure/docker-compose.prod.yml up -d --build \
    caddy dashboard api watcher worker worker-ocr worker-embed worker-index
```
Open `http://<vm-ip>` (or your domain) and log in with `DASHBOARD_USER` / `DASHBOARD_PASSWORD`.

## 4. Move the existing data (optional)
- Database, from your PC: `docker compose exec -T postgres pg_dump -U lawyerai -Fc lawyerai > lawyerai.dump`,
  copy to the VM (`scp`), then `docker compose exec -T postgres pg_restore -U lawyerai -d lawyerai --clean --if-exists < lawyerai.dump`.
- Document files: copy your `DATA_DIR` folder to `$DATA_DIR` on the VM (`scp -r` or `azcopy`). Models: copy `MODELS_DIR`
  too, or let the VM download them on first use.

## 5. Point the desktop app at it
In `desktop/app-config.json` set `appUrl` to `http://<vm-ip>` (or `https://<domain>`), run `npm run dist`, share the new setup file.

## Notes
- `APP_ENV` defaults to `production` here (approved templates only). Set `APP_ENV=development` in `.env` to allow drafts.
- Back up: Azure VM backup on, plus `pg_dump` nightly.
- Update later: `git pull` then rerun the `up -d --build` command.
