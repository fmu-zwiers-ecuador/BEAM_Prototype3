# Diagnose DNS after setup or reboot

From the Pi console, check the mesh interface, gateway, and resolver in that order.

```sh
ip -br addr show bat0
ip route
getent hosts raspberrypi.com
```

On the node, check `systemctl status mesh-boot.service mesh-timesync.service` and read `journalctl -u mesh-boot.service -b`. On the supervisor, check `systemctl status batman-gateway.service dnsmasq` and confirm that the upstream interface has a working route and resolver.

For mesh deployments, use the gateway and DNS settings supplied by the [network setup](../../deploy/network/README.md). Review the installed resolver and DHCP configuration before changing it. An old `/etc/resolv.conf.head` workaround only applies to images that use `resolvconf` to build the active resolver configuration.
