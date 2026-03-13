# systemd timer installation (alternative to cron)

## 1. Copy script and configuration
```bash
sudo mkdir -p /opt/gaia/scripts
sudo cp influx_backup.py /opt/gaia/scripts/
# Create the secrets file (do NOT commit to git)
sudo tee /opt/gaia/scripts/.env.secrets <<ENVEOF
INFLUX_TOKEN=your_token_here
ENVEOF
sudo chmod 600 /opt/gaia/scripts/.env.secrets
```

## 2. Install unit files
```bash
sudo cp systemd/gaia-influx-backup.{service,timer} /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now gaia-influx-backup.timer
```

## 3. Verify
```bash
# Timer status
systemctl status gaia-influx-backup.timer
# List active timers
systemctl list-timers gaia-influx-backup.timer
# Run manually (test)
sudo systemctl start gaia-influx-backup.service
journalctl -u gaia-influx-backup.service -f
```

## 4. cron alternative
```cron
# /etc/cron.d/gaia-influx-backup
INFLUX_TOKEN=your_token_here
INFLUX_URL=http://localhost:8086
INFLUX_ORG=gaia-blu
INFLUX_BUCKETS=gaia_raw,gaia_live,gaia_summary
BACKUP_DIR=/unity/backup/ingestor
RETENTION_DAYS=90

0 1 * * * root /usr/bin/python3 /opt/gaia/scripts/influx_backup.py >> /var/log/gaia_backup.log 2>&1
```

## 5. NFS Unity mount example
```bash
# /etc/fstab
unity.local:/export/backup  /unity/backup  nfs  defaults,_netdev,x-systemd.requires=network-online.target  0 0
```
