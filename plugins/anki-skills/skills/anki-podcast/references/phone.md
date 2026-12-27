# Episodes on the phone

`serve.py` works on the home Wi-Fi: nothing leaves it. The computer must be on and serving **while the phone downloads**;
after that, the episodes are on the phone. The address stays the same the next time, as long as the router gives the
computer the same IP address; if it changes, scan the code again.

| Phone | Way |
|---|---|
| Android, AntennaPod (free, open source) | The button on the page, or "Add podcast → Add podcast by RSS address". Either way it opens a preview: the user must press **Subscribe** there. Playing an episode from the preview does not subscribe. |
| iPhone, Apple Podcasts | The button on the page, or Library → ⋯ → "Follow a Show by URL" with the feed address. Then look for it in Library. |
| iPhone, no app | Tap an episode to play it, or hold the link → "Download Linked File" to keep it in Files. |
| Any phone | Download the MP3 files from the page: they open in the Files app or any player. |
| Pocket Casts, Overcast, Spotify and others that fetch feeds from their own servers | They cannot see an address inside the home. Download the files, or publish the feed. |

**The phone does not open the page.** If it worked before, or the browser says `ERR_ADDRESS_UNREACHABLE`, the phone does not find
the computer on the Wi-Fi: turn the Wi-Fi off and on, on the phone and also on the computer. Otherwise check, in this order: same Wi-Fi (not mobile data, not a guest network), VPN off, and
the firewall of the computer. Windows and macOS ask the first time whether to allow Python: accept for private networks.
On Linux with `ufw`, the user can run `sudo ufw allow from 192.168.0.0/16 to any port 8787 proto tcp`, and delete the rule
afterwards. If the computer has several networks, choose with `--host IP`; if the port is taken, `--port N`.

**Apple Podcasts accepts the show, but it is not in Library.** It has worked with this plain HTTP address on iOS 27, and failed once
on another iPhone, with no error and for an unknown reason. Check Settings → Privacy & Security → Local Network → Podcasts, and
add the address by hand. If it still fails, play or download the episodes from the page.

**Away from home.** It needs an address that also works outside the Wi-Fi. One that stays private is
[Tailscale](https://tailscale.com) (free for personal use), installed on the computer and on the phone with the same
account, with HTTPS certificates turned on in its console. This way has not been tested yet:

```
tailscale serve --bg 8787
uv run "SKILL/scripts/serve.py" "DIR" --base-url https://COMPUTER.TAILNET.ts.net
```

The first command prints the address to use in the second one; only the devices of that account can open it. If Apple
Podcasts fills in the address with `http`, change it to `https`. `tailscale serve reset` undoes it. Propose it, do not
install it on your own: it is an account and a system service.

**Publishing on a web host.** Only if the user asks: the cards leave the computer, and anyone with the address can hear
them. `podcast.py feed DIR --base-url https://their.site/secret-path/` writes `feed.xml` with that address; then the user
uploads the folder (`feed.xml`, `cover.jpg` and the MP3 files). With HTTPS every podcast app accepts it. The feed asks
directories not to list it.
