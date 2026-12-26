"""Persian (fa) translations, keyed by the exact English source string
passed to i18n.tr() in ui/*.py. See xrayui/i18n.py for the lookup rules.
"""
from __future__ import annotations

TRANSLATIONS_FA: dict[str, str] = {
    # -- titlebar.py ----------------------------------------------------
    "Close": "بستن",
    "Minimize": "کوچک کردن",
    "Zoom": "بزرگ‌نمایی",

    # -- tools_panel.py ---------------------------------------------------
    "Ping": "پینگ",
    "Relay TCP delay": "تأخیر TCP رله",
    "Throughput": "توان عبوری",
    "Baseline": "خط پایه",
    "Diagnostics": "عیب‌یابی",
    "Run diagnostics": "اجرای عیب‌یابی",

    # -- subscription_panel.py -------------------------------------------
    "never": "هرگز",
    "{n}m ago": "{n} دقیقه پیش",
    "{n}h ago": "{n} ساعت پیش",
    "{n}d ago": "{n} روز پیش",
    "disabled": "غیرفعال",
    "{amount} left": "{amount} باقی‌مانده",
    "usage unknown": "مصرف نامشخص",
    "expires in {n}d": "انقضا تا {n} روز دیگر",
    "updated {ago}": "به‌روزرسانی {ago}",
    "Subscriptions": "اشتراک‌ها",
    "Update all": "به‌روزرسانی همه",
    "Add": "افزودن",
    "No subscriptions yet.": "هنوز اشتراکی وجود ندارد.",

    # -- rule_editor.py ---------------------------------------------------
    "Edit rule": "ویرایش قانون",
    "Remarks": "توضیحات",
    "Proxy": "پروکسی",
    "Used for": "کاربرد",
    "Main tunnel": "تونل اصلی",
    "Port {port}": "پورت {port}",
    "1 site": "۱ سایت",
    "{count} sites": "{count} سایت",
    "1 app": "۱ برنامه",
    "{count} apps": "{count} برنامه",
    "What this server does right now: the main tunnel, a local proxy "
    "port, or the sites you send through it.":
        "این سرور الان چه کاری می‌کنه: تونل اصلی، پورت پراکسی، یا سایت‌هایی که ازش رد می‌کنی.",
    "The colour is the one its line has on the Routes page.":
        "رنگش همون رنگ خطش توی صفحهٔ مسیرهاست.",
    "Direct": "مستقیم",
    "Block": "مسدود",
    "Action": "عملکرد",
    "Domains (one per line):": "دامنه‌ها (هر خط یک مورد):",
    "IPs / CIDRs (one per line):": "IPها / CIDR (هر خط یک مورد):",
    "Port": "پورت",
    "Any": "همه",
    "Network": "شبکه",
    "Protocol": "پروتکل",
    "Process": "فرایند",
    "Advanced": "پیشرفته",
    "Empty rule": "قانون خالی",
    "This rule would match nothing. Add at least one condition.":
        "این قانون با هیچ‌چیز مطابقت نخواهد داشت. حداقل یک شرط اضافه کنید.",

    # -- server_table.py --------------------------------------------------
    "Name": "نام",
    "Delay": "تأخیر",
    "Transport": "نوع انتقال",
    "Subscription": "اشتراک",
    "Type": "نوع",
    "n/a": "نامشخص",
    "Failed": "ناموفق",
    "QR — {name}": "کد QR — {name}",
    "Copy link": "کپی لینک",

    # -- ping mode and exit flags -------------------------------------------
    "Delay test": "آزمون تأخیر",
    "Round trip (like v2rayN)": "رفت‌وبرگشت (مثل v2rayN)",
    "First connection": "اتصال اول",
    "Round trip times a second request on the connection the first one "
    "opened, which is what v2rayN shows. First connection includes the "
    "time to set the connection up, so the numbers are higher.":
        "«رفت‌وبرگشت» درخواست دوم را روی همان اتصالی که درخواست اول باز کرده "
        "اندازه می‌گیرد؛ عددی که v2rayN نشان می‌دهد. «اتصال اول» زمان برقراری "
        "اتصال را هم شامل می‌شود و به همین دلیل عددها بزرگ‌تر است.",
    "First connection: {time}": "اتصال اول: {time}",
    "Exits in {country} · {ip}": "خروج از {country} · {ip}",
    "Exits in {country}": "خروج از {country}",
    "Press Test to find out where this server exits":
        "برای فهمیدن محل خروج این سرور، دکمهٔ تست را بزنید",

    # -- dns_dialog.py ------------------------------------------------------
    "Preset:": "الگو:",
    "Resolvers (one per line, in order):": "سرورهای DNS (هر خط یک مورد، به ترتیب):",
    "Leave empty to keep the template's servers.": "برای حفظ سرورهای پیش‌فرض قالب، خالی بگذارید.",
    "Use literal IPs — a hostname needs another resolver to look it up first.":
        "از آی‌پی مستقیم استفاده کنید — نام میزبان به یک سرور DNS دیگر برای یافتنش نیاز دارد.",
    "Query strategy:": "راهبرد پرس‌وجو:",
    "Template default": "پیش‌فرض قالب",
    "Static overrides (domain = address):": "بازنویسی‌های ثابت (دامنه = آدرس):",
    "Domestic DNS (for sites that go direct):": "DNS داخلی (برای سایت‌هایی که مستقیم می‌روند):",
    "Off": "خاموش",
    "Resolve bypassed sites with this computer's own DNS":
        "ترجمه سایت‌های مستقیم با DNS خود این کامپیوتر",
    "Resolves sites in Routing bypass using this computer's own DNS. "
    "Only applies when Domestic DNS is empty. "
    "Takes effect on the next connection.":
        "سایت‌های موجود در بخش دامنه‌های مستقیم را با DNS خود این کامپیوتر ترجمه می‌کند. "
        "فقط وقتی اعمال می‌شود که DNS داخلی خالی باشد. "
        "در اتصال بعدی اعمال می‌شود.",
    "Disabled because Domestic DNS is set, which takes precedence. "
    "Clear Domestic DNS to use this computer's own DNS for bypassed sites.":
        "غیرفعال است چون DNS داخلی تنظیم شده و اولویت دارد. "
        "برای استفاده از DNS خود این کامپیوتر برای سایت‌های مستقیم، DNS داخلی را پاک کنید.",
    "Resolve other sites through the tunnel": "پرس‌وجوی DNS سایر سایت‌ها از طریق تونل",
    "DNS queries for other sites go through the tunnel; "
    "the proxy and any resolver hostname still resolve directly.":
        "پرس‌وجوهای DNS برای سایر سایت‌ها از طریق تونل انجام می‌شود؛ "
        "پروکسی و هر نام میزبان سرور DNS همچنان مستقیم پرس‌وجو می‌شوند.",
    "DNS queries leave over your normal connection, not the tunnel.":
        "پرس‌وجوهای DNS از اتصال عادی شما خارج می‌شوند، نه از تونل.",
    "Parallel query": "پرس‌وجوی موازی",
    "Serve stale": "پاسخ‌گویی با داده کهنه",
    "Raw DNS override (replaces everything above):": "بازنویسی خام DNS (جایگزین همه موارد بالا):",
                "Validating…": "در حال بررسی…",
    "Validation failed": "بررسی ناموفق بود",

    # -- core/dns.py validation-reason templates (value + template, see
    # ui/dns_dialog.py._save) -- {value} is the user's own raw input and
    # stays untranslated wherever it appears.
    "{value}: a server address cannot contain spaces": "{value}: آدرس سرور نمی‌تواند فاصله داشته باشد",
    "{value}: no server after the scheme": "{value}: پس از پیشوند، سروری مشخص نشده است",
    "{value}: a port needs a scheme — try udp://{value} or tcp://{value}":
        "{value}: پورت به یک پیشوند نیاز دارد — udp://{value} یا tcp://{value} را امتحان کنید",
    "{value}: expected an IP, a hostname, or a scheme such as https:// tcp:// udp:// quic://":
        "{value}: یک آی‌پی، نام میزبان یا پیشوندی مانند https:// tcp:// udp:// quic:// موردنیاز است",
    "{value}: invalid port": "{value}: پورت نامعتبر",
    "{value}: use the resolver's IP address": "{value}: از آدرس آی‌پی سرور DNS استفاده کنید",
    "{value}: asks the OS resolver, which this app points back at Xray — a loop":
        "{value}: از سرور DNS سیستم‌عامل می‌پرسد که این برنامه آن را دوباره به Xray برمی‌گرداند — یک حلقه",
    "{value}: needs a matching inbound and sniffing setup this app does not ship":
        "{value}: به یک ورودی و تنظیم sniffing متناظر نیاز دارد که این برنامه ارائه نمی‌دهد",

    # -- widgets.py ---------------------------------------------------------
    "Connection": "اتصال",
    "DISCONNECTED": "قطع شده",
    "CONNECTED": "متصل",
    "Relay": "رله",
    "Xray process": "پردازه Xray",
    "Interface": "رابط شبکه",
    "Source IPv4": "IPv4 مبدأ",
    "Gateway": "دروازه",
    "Tunnel ifIndex": "ifIndex تونل",
    "Tunnel device": "دستگاه تونل",
    "Used this session": "مصرف این نشست",
    "Servers": "سرورها",
    "Filter by name or address…": "فیلتر بر اساس نام یا آدرس…",
    "Import": "وارد کردن",
    "Test": "تست",
    "Real delay": "تأخیر واقعی",
    "TCP ping": "پینگ TCP",
    "Use fastest": "استفاده از سریع‌ترین",
    "Remove failed": "حذف ناموفق‌ها",
    "Remove duplicates": "حذف موارد تکراری",
    "Cancel": "انصراف",
    "No share link": "بدون لینک اشتراک",
    "No share link for this server type.": "برای این نوع سرور لینک اشتراکی وجود ندارد.",
    "Set active": "تنظیم به‌عنوان فعال",
    "Edit": "ویرایش",
    "Clone": "تکثیر",
    "Test real delay": "تست تأخیر واقعی",
    "Copy share link": "کپی لینک اشتراک",
    "Show QR": "نمایش QR",
    "Delete": "حذف",

    # -- routing_dialog.py ----------------------------------------------
    "Match": "مورد تطبیق",
    "port {port}/{network}": "پورت {port}/{network}",
    "port {port}": "پورت {port}",
    "{n} process(es)": "{n} فرایند",
    "(matches everything)": "(با همه‌چیز مطابقت دارد)",
    "(no remarks)": "(بدون توضیحات)",
    "Bypass & routing": "دور زدن و مسیریابی",
    "Active routing:": "مسیریابی فعال:",
    "Simple": "ساده",
    "Rule sets": "مجموعه قوانین",
    "Bypass the tunnel (go direct)": "دور زدن تونل (مستقیم)",
    "Low usage — bypass Windows telemetry/update chatter":
        "مصرف کم — دور زدن ترافیک تله‌متری/به‌روزرسانی ویندوز",
    "Low usage — bypass macOS update/telemetry chatter":
        "مصرف کم — دور زدن ترافیک به‌روزرسانی/تله‌متری macOS",
    "Block ads && trackers": "مسدودسازی تبلیغات و ردیاب‌ها",
    "Local network / private IPs direct": "شبکه محلی / آی‌پی‌های خصوصی مستقیم",
    "Iran sites && IPs direct": "سایت‌ها و آی‌پی‌های ایران مستقیم",
    "Russia sites && IPs direct": "سایت‌ها و آی‌پی‌های روسیه مستقیم",
    "China sites && IPs direct": "سایت‌ها و آی‌پی‌های چین مستقیم",
    "Bypass domains (one per line — direct):": "دامنه‌های مستقیم (هر خط یک مورد):",
    'Bypassed sites resolve via the tunnel unless Domestic DNS or '
    '"Resolve bypassed sites with this computer\'s own DNS" is set in DNS settings.':
        "سایت‌های مستقیم از طریق DNS تونل ترجمه می‌شوند مگر اینکه «DNS داخلی» یا "
        "«ترجمه سایت‌های مستقیم با DNS خود این کامپیوتر» در تنظیمات DNS تنظیم شده باشد.",
    "Bypass IPs / CIDRs (one per line — direct):": "IPها / CIDR مستقیم (هر خط یک مورد):",
    "Force through tunnel (one per line — proxy):": "اجبار به تونل (هر خط یک مورد):",
    "Empty": "خالی",
    "Global": "سراسری",
    "Like Simple": "مشابه ساده",
    "Chocolate4U Iran rules": "قوانین ایران Chocolate4U",
    "Duplicate": "تکثیر",
    "From file…": "از فایل…",
    "From clipboard": "از کلیپ‌بورد",
    "From URL…": "از URL…",
    "Export": "خروجی گرفتن",
    "To file…": "به فایل…",
    "Copy to clipboard": "کپی به کلیپ‌بورد",
    "Name:": "نام:",
    "Domain strategy:": "راهبرد دامنه:",
    "Inherit": "به ارث بردن",
    "Unnamed": "بدون‌نام",
    "Fetching Chocolate4U Iran rules…": "در حال دریافت قوانین ایران Chocolate4U…",
    "Import failed": "وارد کردن ناموفق بود",
    "Nothing to import.": "چیزی برای وارد کردن نیست.",
    "Imported {n} set(s), skipped {skipped} rule(s).":
        "{n} مجموعه وارد شد، {skipped} قانون نادیده گرفته شد.",
    "Delete set": "حذف مجموعه",
    "Delete '{name}'?": "'{name}' حذف شود؟",
    "Import rule sets": "وارد کردن مجموعه قوانین",
    "Import from URL": "وارد کردن از URL",
    "URL:": "URL:",
    "Fetching {url}…": "در حال دریافت {url}…",
    "Copied to clipboard.": "در کلیپ‌بورد کپی شد.",
    "Export rule set": "خروجی گرفتن از مجموعه قوانین",
    "Export failed": "خروجی گرفتن ناموفق بود",

    # -- dialogs.py: ImportDialog ------------------------------------------
    "Import profiles": "وارد کردن سرورها",
    "Paste vless:// or wireguard:// links, a WireGuard .conf, or a base64 subscription…":
        "لینک‌های vless:// یا wireguard://، یک فایل WireGuard .conf یا یک اشتراک base64 را جای‌گذاری کنید…",
    "Paste a full Xray config, a WireGuard .conf, or a profile JSON…":
        "یک پیکربندی کامل Xray، فایل WireGuard .conf یا JSON یک سرور را جای‌گذاری کنید…",
    "Link / Subscription": "لینک / اشتراک",
    "QR image": "تصویر QR",
    "Choose image…": "انتخاب تصویر…",
    "Decode a vless:// or wireguard:// link from a QR code image.":
        "یک لینک vless:// یا wireguard:// را از تصویر کد QR بخوان.",
    "No valid profiles found.": "هیچ سرور معتبری یافت نشد.",

    # -- dialogs.py: ProfileEditDialog --------------------------------------
    "Edit profile": "ویرایش سرور",
    "Form": "فرم",
    "Raw JSON": "JSON خام",
    "Address": "آدرس",
    "UUID / private key": "UUID / کلید خصوصی",
    "Peer / Reality public key": "کلید عمومی Peer / Reality",
    "VMess security": "امنیت VMess",
    "Method": "روش",
    "Encryption": "رمزگذاری",
    "Flow": "جریان (Flow)",
    "Security": "امنیت",
    "Fingerprint": "اثر انگشت TLS",
    "Reality sid": "شناسه کوتاه (sid) در Reality",
    "Reality spiderX": "spiderX در Reality",
    "Path": "مسیر",
    "Host": "میزبان",
    "gRPC service": "سرویس gRPC",
    "Pinned cert SHA-256": "SHA-256 گواهی پین‌شده",
    "Obfuscation password": "رمز عبور مبهم‌سازی",
    "Local address": "آدرس محلی",
    "Preshared key": "کلید از‌پیش‌مشترک",
    "Reserved": "رزرو شده",
    "Keepalive (s)": "Keepalive (ثانیه)",
    "Header type": "نوع هدر",
    "xhttp extra (JSON)": "xhttp extra (JSON)",
    "Connections to the server": "اتصال‌ها به سرور",
    "ECH config list": "فهرست تنظیمات ECH",
    "Verify cert name": "تأیید نام گواهی",
    "Port-hopping range": "بازه پورت‌پرشی",
    "Hop interval (s)": "فاصله پرش (ثانیه)",
    "This server's link asks to skip certificate checks. This Xray "
    "version no longer allows that — pin the certificate's SHA-256 "
    "instead.":
        "لینک این سرور درخواست نادیده گرفتن بررسی گواهی را دارد. این نسخه از Xray دیگر "
        "این کار را مجاز نمی‌داند — به‌جای آن SHA-256 گواهی را پین کنید.",
    "Private key": "کلید خصوصی",
    "Password": "رمز عبور",
    "Username": "نام کاربری",
    "Address is required.": "وارد کردن نشانی الزامی است.",
    "The username for logging in to the proxy.": "نام کاربری برای ورود به پراکسی.",
    "Only needed if the proxy requires authentication.":
        "فقط زمانی لازم است که پراکسی به احراز هویت نیاز داشته باشد.",
    "HTTP (optionally over TLS), SOCKS5, or others. A proxy your office gives you, like proxy.example.com:3128? Pick http.":
        "HTTP (در صورت نیاز با TLS)، SOCKS5 یا سایر پروتکل‌ها. برای پراکسی محل کار، مانند proxy.example.com:3128، گزینهٔ http را انتخاب کنید.",
    "Peer public key": "کلید عمومی Peer",
    "Reality public key": "کلید عمومی Reality",
    "Invalid JSON": "JSON نامعتبر",
    "A server is written as one JSON object, inside { }.":
        "هر سرور به‌صورت یک شیء JSON داخل { } نوشته می‌شود.",
    "Invalid xhttp extra": "xhttp extra نامعتبر",
    "xhttp extra must be a JSON object, e.g. {\"headers\": {\"X-Extra\": \"1\"}}.":
        "xhttp extra باید یک شیء JSON باشد، مثلاً {\"headers\": {\"X-Extra\": \"1\"}}.",
    "Invalid port range": "بازه پورت نامعتبر",
    "Port-hopping range must look like 20000-30000 "
    "(or a comma-separated list of ranges/ports), "
    "with every port 1-65535.":
        "بازه پورت‌پرشی باید مانند 20000-30000 باشد (یا فهرستی از بازه‌ها/پورت‌ها با کاما جدا شده)، "
        "با هر پورت بین 1 تا 65535.",
    "Invalid pinned certificate": "گواهی پین‌شده نامعتبر",
    "Pinned cert SHA-256 must be 64 hex characters "
    "(colons and spaces are fine and will be removed).":
        "SHA-256 گواهی پین‌شده باید 64 کاراکتر هگز باشد "
        "(دونقطه و فاصله مشکلی ندارد و حذف خواهد شد).",
    "Missing fields": "فیلدهای ناقص",
    "Invalid server": "سرور نادرسته",
    "Anti-filter: \"{field}\" takes a number or a range like 10-20.":
        "ضدفیلتر: تو «{field}» یه عدد یا یه بازه مثل 10-20 بنویس.",
    "Anti-filter: \"Packets\" is tlshello or a range like 1-3.":
        "ضدفیلتر: «Packets» یا tlshello هست یا یه بازه مثل 1-3.",
    "Saved. These lines are not addresses, so they are ignored: {lines}":
        "ذخیره شد. این خط‌ها نشانی نیستن و نادیده گرفته می‌شن: {lines}",
    "Unknown protocol: {name}": "این پروتکل رو نمی‌شناسم: {name}",
    "The port must be a number from 1 to 65535.": "پورت باید عددی از ۱ تا ۶۵۵۳۵ باشه.",
    "The address is only the server's name or IP, without http:// or spaces.":
        "تو نشانی فقط اسم یا IP سرور رو بنویس، بدون http:// و فاصله.",
    "Address and UUID / private key are required.": "آدرس و UUID / کلید خصوصی الزامی هستند.",
    "WireGuard peer public key is required.": "کلید عمومی Peer در WireGuard الزامی است.",
    "Default": "پیش‌فرض",
    "0 lets Xray pick its own default. Otherwise 5-3600 seconds.":
        "0 یعنی Xray مقدار پیش‌فرض خودش را انتخاب کند. در غیر این صورت 5 تا 3600 ثانیه.",
    "Leave 0 to let the congestion control pick (BBR).":
        "برای انتخاب خودکار توسط کنترل ازدحام (BBR) روی 0 بگذارید.",

    # -- masque_dialog.py -----------------------------------------------------
    "MASQUE": "ماسک",
    "HTTP version": "نسخه HTTP",
    "The MASQUE carrier: h2 (HTTP/2) or h3 (HTTP/3).":
        "ناقل ماسک: h2 (HTTP/2) یا h3 (HTTP/3).",
    "Pick the one your endpoint answers on.":
        "آن را انتخاب کنید که سرور شما روی آن پاسخ می‌دهد.",
    "Public key": "کلید عمومی",
    "The endpoint's P-256 public key.":
        "کلید عمومی P-256 سرور مقصد.",
    "Your P-256 device private key. Masked; never shown in errors or logs.":
        "کلید خصوصی P-256 دستگاه شما. مخفی است و هرگز در خطاها یا لاگ‌ها نمایش داده نمی‌شود.",
    "Paste it from your WARP identity.":
        "آن را از هویت WARP خود بچسبانید.",
    "Tunnel addresses": "آدرس‌های تونل",
    "The tunnel's IP addresses, comma or newline separated.":
        "آدرس‌های IP تونل، جداشده با ویرگول یا خط جدید.",
    "162.158.74.187/32, 2606:4700::1/128": "162.158.74.187/32, 2606:4700::1/128",
    "Remote DNS": "DNS از راه دور",
    "Literal IP addresses to resolve through the tunnel.":
        "آدرس‌های IP صریح برای حل از طریق تونل.",
    "1.1.1.1": "1.1.1.1",
    "Import identity…": "وارد کردن هویت…",
    "Paste a WARP identity JSON to fill the keys and addresses.":
        "JSON هویت WARP را بچسبانید تا کلیدها و آدرس‌ها پر شوند.",
    "Copy the identity block your provider exported.":
        "بلوک هویتی که ارائه‌دهنده‌تان خروجی داده را کپی کنید.",
    "Import identity": "وارد کردن هویت",
    "Paste the WARP identity JSON:": "JSON هویت WARP را بچسبانید:",
    "That identity could not be read.": "این هویت قابل خواندن نبود.",
    "Test endpoint": "تست سرور",
    "Checks whether this endpoint answers through a real "
    "tunnel. Runs in the background; the button becomes "
    "Cancel while it works.":
        "بررسی می‌کند که سرور از طریق تونل واقعی پاسخ می‌دهد یا نه. در پس‌زمینه اجرا "
        "می‌شود؛ تا پایان کار دکمه به «انصراف» تبدیل می‌شود.",
    "A few seconds, at most about 8.": "چند ثانیه، حداکثر حدود ۸.",
    "Endpoint answered over {v} in {ms} ms.": "سرور از طریق {v} در {ms} میلی‌ثانیه پاسخ داد.",
    "The endpoint test could not be run.": "تست سرور قابل اجرا نبود.",
    "Cancelled.": "لغو شد.",
    "The tunnel process stopped.": "فرآیند تونل متوقف شد.",
    "The tunnel did not start in time.": "تونل به‌موقع راه‌اندازی نشد.",
    "The endpoint could not be reached.": "به سرور دسترسی ممکن نبود.",
    "The HTTP version is not supported.": "نسخه HTTP پشتیبانی نمی‌شود.",
    "The health check URL is not allowed.": "آدرس بررسی سلامت مجاز نیست.",
    "The endpoint answered with an error status.": "سرور با کد خطا پاسخ داد.",
    "Remote DNS must be literal IP addresses.": "DNS از راه دور باید آدرس‌های IP صریح باشد.",
    "This MASQUE profile is incomplete.": "این پروفایل ماسک کامل نیست.",
    "Hop {hop}: MASQUE is only verified as the first hop (entry) of a chain.":
        "پرش {hop}: ماسک فقط به‌عنوان اولین پرش (ورودی) زنجیره تأیید شده است.",
    "Hop {hop}: MASQUE H3 (QUIC) chains are not verified yet; use H2.":
        "پرش {hop}: زنجیره‌های ماسک H3 (QUIC) هنوز تأیید نشده‌اند؛ از H2 استفاده کنید.",
    "A WARP identity needs the private key, public key and addresses together.":
        "هویت WARP به کلید خصوصی، کلید عمومی و آدرس‌ها به‌صورت هم‌زمان نیاز دارد.",
    "A WARP identity and a username/password are two different auth modes; keep only one.":
        "هویت WARP و نام کاربری/رمز عبور دو روش احراز هویت متفاوت‌اند؛ فقط یکی را نگه دارید.",

    # -- dialogs.py: SettingsDialog ------------------------------------------
    "Settings": "تنظیمات",
    "Ping target": "مقصد پینگ",
    "Throughput sample (s)": "نمونه‌برداری توان عبوری (ثانیه)",
    "Tunnel MTU": "MTU تونل",
    "Tunnel MTU. Lower leaves more headroom for encapsulation; "
    "higher reduces per-packet overhead. 1420 is a safe default.":
        "MTU تونل. مقدار کمتر فضای بیشتری برای کپسوله‌سازی می‌گذارد؛ "
        "مقدار بیشتر سربار هر بسته را کاهش می‌دهد. 1420 مقداری امن و پیش‌فرض است.",
    "Xray log level": "سطح لاگ Xray",
    "Block the internet if the VPN drops (kill switch)":
        "مسدود کردن اینترنت وقتی VPN قطع می‌شود (کلید قطع)",
    "Applies from the next connect.": "از اتصال بعدی اعمال می‌شود.",
    "If the tunnel dies while you are connected, your traffic is "
    "blocked instead of falling back to your normal connection and "
    "leaking your real IP. Turn it off and disconnect to get your "
    "internet back.":
        "اگر تونل در حین اتصال از کار بیفتد، ترافیک شما به‌جای برگشت به "
        "اتصال معمولی و نشت آدرس واقعی‌تان، مسدود می‌شود. برای بازگشت "
        "اینترنت، آن را خاموش کنید و قطع شوید.",
    "Protects an account that bans your real IP if the VPN drops.":
        "حسابی را که در صورت قطع VPN، آدرس واقعی شما را مسدود می‌کند، محافظت می‌کند.",
    "VPN dropped: internet is blocked. Reconnect, or press "
    "Disconnect to restore normal internet.":
        "VPN قطع شد: اینترنت مسدود است. دوباره وصل شوید، یا برای بازگشت "
        "به اینترنت معمولی «قطع اتصال» را بزنید.",
    "Check for updates": "بررسی به‌روزرسانی",
    "Geo data": "داده‌های جغرافیایی",
    "Source": "منبع",
    "Update now": "به‌روزرسانی اکنون",
    "Auto-update every (hours)": "به‌روزرسانی خودکار هر (ساعت)",
    "Startup": "راه‌اندازی",
    "Start sushTun when I log in": "اجرای sushTun هنگام ورود من",
    "Start minimized to the tray": "شروع به‌صورت کوچک‌شده در نوار سیستم",
    "Connect automatically on start": "اتصال خودکار هنگام شروع",
    "Backup && restore": "پشتیبان‌گیری و بازیابی",
    "A backup file contains your server passwords in plain text — "
    "store and share it carefully.":
        "فایل پشتیبان شامل رمزهای عبور سرورهای شماست به‌صورت متن ساده — "
        "آن را با احتیاط نگه‌داری و به اشتراک بگذارید.",
    "Back up…": "پشتیبان‌گیری…",
    "Restore…": "بازیابی…",
    "Anti-filter": "ضدفیلتر",
    "Enabled": "فعال",
    "Packets": "بسته‌ها",
    "Length": "طول",
    "Interval": "فاصله زمانی",
    "Max split": "حداکثر تقسیم",
    "Multiplexing": "چندگانه‌سازی (Multiplexing)",
    "Concurrency": "هم‌روندی",
    "Sniffing": "شناسایی ترافیک (Sniffing)",
    "Route only": "فقط مسیریابی",
    "Local proxy": "پروکسی محلی",
    "User": "کاربر",
    "LAN sharing is on with no password — anyone on your network can use this proxy.":
        "اشتراک‌گذاری در شبکه محلی بدون رمز عبور فعال است — هرکسی در شبکه شما می‌تواند "
        "از این پروکسی استفاده کند.",
    "Default TLS fingerprint": "اثر انگشت پیش‌فرض TLS",
    "(off)": "(خاموش)",
    "Never updated": "هرگز به‌روزرسانی نشده",
    "Updated {n}m ago": "{n} دقیقه پیش به‌روزرسانی شد",
    "Updated {n}h ago": "{n} ساعت پیش به‌روزرسانی شد",
    "Updating…": "در حال به‌روزرسانی…",
    "Back up sushTun": "پشتیبان‌گیری از sushTun",
    "Backup failed": "پشتیبان‌گیری ناموفق بود",
    "Backup complete": "پشتیبان‌گیری کامل شد",
    "Saved to {path}": "در {path} ذخیره شد",
    "Restore sushTun backup": "بازیابی پشتیبان sushTun",
    "Restore backup": "بازیابی پشتیبان",
    "This replaces your current servers and settings with the backup's. Continue?":
        "این کار سرورها و تنظیمات فعلی شما را با نسخه پشتیبان جایگزین می‌کند. ادامه می‌دهید؟",
    "Restore failed": "بازیابی ناموفق بود",
    "Restore complete": "بازیابی کامل شد",
    "Restored. sushTun will reload your settings and servers.":
        "بازیابی شد. sushTun تنظیمات و سرورهای شما را دوباره بارگذاری می‌کند.",
    "Settings invalid": "تنظیمات نامعتبر است",
    "Startup setting failed": "تنظیم راه‌اندازی ناموفق بود",
    "Not supported on macOS yet.": "هنوز در macOS پشتیبانی نمی‌شود.",
    "Install the .deb package to start sushTun at login.":
        "برای اجرای sushTun هنگام ورود، بسته .deb را نصب کنید.",
    "Can't tell which user to start sushTun for.":
        "مشخص نیست sushTun باید برای کدام کاربر اجرا شود.",

    # -- dialogs.py: SubscriptionEditDialog ----------------------------------
    "Edit subscription": "ویرایش اشتراک",
    "0 (default)": "0 (پیش‌فرض)",
    "Only keep servers whose name matches (regex)": "فقط سرورهایی که نامشان مطابقت دارد (regex)",
    "Name filter": "فیلتر نام",
    "Missing URL": "URL موجود نیست",
    "Subscription URL is required.": "URL اشتراک الزامی است.",
    "Invalid subscription URL": "URL اشتراک نامعتبر است",
    "Subscription URL must start with http:// or https://.":
        "URL اشتراک باید با http:// یا https:// شروع شود.",
    "Invalid name filter": "فیلتر نام نامعتبر است",

    # -- core/alerts.py (value+template, see ui/main_window.py._check_alerts) -
    "Critical: only {amount} data left": "هشدار جدی: فقط {amount} داده باقی مانده",
    "Low data: {amount} left ({percent})": "داده کم: {amount} باقی مانده ({percent})",
    "Subscription expires in {n} days": "اشتراک تا {n} روز دیگر منقضی می‌شود",

    # -- hover help (help.py): what each control does, plus an example ---
    "How long this connection has been up.":
        "مدت زمانی که این اتصال برقرار بوده.",
    "Handy for noticing that a call dropped the tunnel an hour ago.":
        "اگر وسط یک تماس تونل قطع شده باشد، از روی این زمان می‌فهمید.",
    "Turns the tunnel on. Your internet then goes through the active server (the one with the dot), following your routing rules.":
        "تونل را روشن می‌کند. از این به بعد اینترنت شما با قوانین مسیریابی از طریق سرور فعال (همان که کنارش نقطه دارد) می‌رود.",
    "Press it before settling into a café's Wi-Fi, then forget about it.":
        "قبل از نشستن پشت وای‌فای کافه بزنیدش و دیگر فراموشش کنید.",
    "Turns the tunnel off and puts your network back the way it was.":
        "تونل را خاموش می‌کند و شبکه را به همان حالت قبلی برمی‌گرداند.",
    "A site that dislikes VPNs? One click and you're on your normal connection again.":
        "سایتی با VPN کنار نمی‌آید؟ یک کلیک و دوباره روی اینترنت معمولی خودتان هستید.",
    "The server you are using, its protocol and delay, the network adapter, and the country your traffic comes out in.":
        "سروری که استفاده می‌کنید، پروتکل و تأخیرش، کارت شبکه‌ای که کار می‌کند و کشوری که ترافیک شما از آنجا بیرون می‌آید.",
    "Flag not where you wanted to be? Pick another server.":
        "پرچم کشوری نیست که می‌خواستید؟ یک سرور دیگر انتخاب کنید.",
    "How fast data is flowing through the tunnel right now.":
        "همین حالا چقدر داده از تونل رد می‌شود.",
    "Watch it while a download runs to see what the server can really do.":
        "وسط یک دانلود نگاهش کنید تا ببینید سرور واقعاً چقدر زور دارد.",
    "How much data has gone through the tunnel since you connected.":
        "از لحظه‌ای که وصل شدید تا حالا چقدر داده از تونل گذشته است.",
    "Keeping an eye on a monthly data cap? Check it here.":
        "حجم ماهانه دارید و حواستان به آن است؟ همین‌جا ببینید.",
    "Restarts the connection so the change you just made takes effect.":
        "اتصال را از نو راه می‌اندازد تا تغییری که همین الان دادید اعمال شود.",
    "Changed the routing mode while connected? Press this and it applies in a few seconds.":
        "وقتی وصلید حالت مسیریابی را عوض کردید؟ این را بزنید تا چند ثانیه‌ی دیگر اعمال شود.",
    "Extra tools for when the connection misbehaves.":
        "ابزارهای اضافه برای وقتی اتصال بدقلقی می‌کند.",
    "The internet feels stuck after a crash? Open this and restore the network.":
        "بعد از یک خرابی اینترنت قفل کرده؟ این منو را باز کنید و شبکه را بازگردانی کنید.",
    "Undoes the tunnel's changes to your routes, DNS and hotspot sharing so the internet works normally again.":
        "تغییراتی را که تونل در مسیرها، DNS و اشتراک هات‌اسپات داده برمی‌گرداند تا اینترنت دوباره عادی کار کند.",
    "Closed the app badly and now no site loads? Try this first.":
        "برنامه را بد بستید و حالا هیچ سایتی باز نمی‌شود؟ اول این را امتحان کنید.",
    "The largest packet WireGuard sends (MTU). Lower it if big pages stall.":
        "بزرگ‌ترین بسته‌ای که WireGuard می‌فرستد (MTU). اگر صفحه‌های سنگین گیر می‌کنند آن را کمتر کنید.",
    "Paste share links (vless://, vmess://, trojan:// and so on), a WireGuard .conf, or a subscription address.":
        "لینک‌های اشتراکی (مثل vless://، vmess:// و trojan://)، یک فایل WireGuard .conf یا آدرس یک اشتراک را اینجا بچسبانید.",
    "A friend's message with a link? Paste the whole thing.":
        "دوستتان یک لینک فرستاده؟ کل متن را همین‌جا بچسبانید.",
    "Paste a full Xray config, a WireGuard .conf or a profile in JSON.":
        "یک پیکربندی کامل Xray، یک فایل WireGuard .conf یا یک پروفایل JSON را اینجا بچسبانید.",
    "Moving a server over from another app that exports JSON.":
        "وقتی می‌خواهید سروری را از برنامه‌ای که خروجی JSON می‌دهد منتقل کنید.",
    "Pick a picture (png, jpg or bmp) that contains a QR code.":
        "یک عکس (png، jpg یا bmp) که کد QR داخلش باشد انتخاب کنید.",
    "Screenshot the QR code, then choose the screenshot.":
        "از کد QR اسکرین‌شات بگیرید و همان را انتخاب کنید.",
    "The picture that will be read. Use the button to choose another.":
        "عکسی که خوانده می‌شود. برای عوض کردنش از دکمه استفاده کنید.",
    "Empty? Press Choose image.":
        "خالی است؟ «انتخاب تصویر» را بزنید.",
    "The whole server as JSON, one object inside { }.":
        "کل سرور به‌صورت JSON، یک شیء داخل { }.",
    "Handy for experts; most people can ignore it.":
        "برای حرفه‌ای‌ها؛ بیشتر آدم‌ها می‌توانند نادیده‌اش بگیرند.",
    "Shows the rarely needed fields.":
        "فیلدهایی را نشان می‌دهد که کمتر لازم می‌شوند.",
    "Skip it unless your provider's instructions mention one.":
        "اگر راهنمای ارائه‌دهنده‌تان اسمی از این‌ها نبرده، سراغشان نروید.",
    "How this subscription is named in your lists.":
        "اسمی که این اشتراک در فهرست‌هایتان دارد.",
    "Your provider's name, so you know whose servers these are.":
        "اسم ارائه‌دهنده، تا بدانید این سرورها مال کیست.",
    "The web address that hands out the server list.":
        "آدرس اینترنتی که فهرست سرورها را می‌دهد.",
    "Paste the link your provider gave you.":
        "لینکی را که ارائه‌دهنده به شما داده بچسبانید.",
    "A subscription that is switched off is kept but skipped by Update all.":
        "اشتراکِ خاموش نگه داشته می‌شود، ولی «به‌روزرسانی همه» از آن رد می‌شود.",
    "Pause a provider whose plan ran out without losing the link.":
        "اشتراکی که حجمش تمام شده را بدون گم کردن لینک موقتاً کنار بگذارید.",
    "How often this list refreshes by itself. 0 uses the app-wide interval.":
        "هر چند ساعت یک‌بار این فهرست خودش به‌روز شود. صفر یعنی همان فاصله‌ی کلی برنامه.",
    "24 refreshes it once a day.":
        "عدد 24 یعنی روزی یک‌بار.",
    "A pattern (regex) for server names. Only servers whose name matches it are kept; empty keeps them all.":
        "یک الگو (regex) برای اسم سرورها. فقط سرورهایی که اسمشان با آن بخواند می‌مانند؛ خالی یعنی همه می‌مانند.",
    "DE|NL keeps just the German and Dutch servers.":
        "DE|NL فقط سرورهای آلمان و هلند را نگه می‌دارد.",
    "The app name sent when downloading the list. Some providers send different lists depending on it.":
        "اسمی که موقع دانلود فهرست فرستاده می‌شود. بعضی ارائه‌دهنده‌ها بسته به آن فهرست متفاوتی می‌دهند.",
    "Leave the default unless your provider tells you to change it.":
        "اگر ارائه‌دهنده نگفته عوضش کنید، همان پیش‌فرض را نگه دارید.",
    "Reads a link from a picture of a QR code.":
        "لینک را از روی عکسِ یک کد QR می‌خواند.",
    "A screenshot of the QR code your provider showed you.":
        "اسکرین‌شاتی از کد QR که ارائه‌دهنده نشانتان داده.",
    "The usual fields, one per setting.":
        "فیلدهای معمول، هر تنظیم یک فیلد.",
    "Fix a port or a name without touching anything else.":
        "پورت یا اسم را درست کنید بی‌آنکه به چیز دیگری دست بزنید.",
    "The whole server as JSON. When this tab is open, Save uses the JSON instead of the form.":
        "کل سرور به‌صورت JSON. وقتی این برگه باز است، ذخیره از JSON استفاده می‌کند نه از فرم.",
    "Paste in a field the form doesn't have.":
        "فیلدی را که در فرم نیست همین‌جا اضافه کنید.",
    "How this server appears in your list. Just for you; it doesn't change how it connects.":
        "اسمی که این سرور در فهرستتان دارد. فقط برای خودتان است و روی نحوه‌ی اتصال اثری ندارد.",
    "\"Berlin, fast\" is easier to find next week than \"server-7\".":
        "«برلین، سریع» را هفته‌ی بعد راحت‌تر از «server-7» پیدا می‌کنید.",
    "The language the server speaks. It must match what the server runs; the form only shows the fields that protocol needs.":
        "زبانی که سرور با آن حرف می‌زند. باید با چیزی که سرور اجرا می‌کند یکی باشد؛ فرم فقط فیلدهای لازمِ همان پروتکل را نشان می‌دهد.",
    "Provider says \"VLESS + Reality\"? Pick vless here.":
        "ارائه‌دهنده گفته «VLESS + Reality»؟ اینجا vless را انتخاب کنید.",
    "The server's address: a domain name or an IP address.":
        "آدرس سرور: یک نام دامنه یا یک آدرس IP.",
    "de1.example.com, exactly as your provider wrote it.":
        "de1.example.com، دقیقاً همان‌طور که ارائه‌دهنده نوشته.",
    "The port the server listens on. 443 is the usual one.":
        "پورتی که سرور رویش گوش می‌دهد. معمولاً 443 است.",
    "443 looks like ordinary web traffic.":
        "پورت 443 شبیه ترافیک عادی وب دیده می‌شود.",
    "Your login on the server: a UUID for VLESS and VMess, the password for Trojan, Shadowsocks and Hysteria2, or your private key for WireGuard.":
        "رمز ورود شما به سرور: برای VLESS و VMess یک UUID، برای Trojan و Shadowsocks و Hysteria2 رمز عبور، و برای WireGuard کلید خصوصی.",
    "Copy it from your provider's page; one wrong character and it won't connect.":
        "از صفحه‌ی ارائه‌دهنده کپی کنید؛ با یک نویسه‌ی اشتباه وصل نمی‌شود.",
    "The server's public key. For Reality it comes from your provider; for WireGuard it is the peer's public key, the other end of the tunnel.":
        "کلید عمومی سرور. برای Reality ارائه‌دهنده می‌دهد؛ برای WireGuard کلید عمومی طرف مقابل است، یعنی آن سرِ تونل.",
    "Paste it exactly as given.":
        "دقیقاً همان‌طور که داده شده بچسبانید.",
    "How VMess scrambles your data. Auto picks a good option for your device.":
        "VMess داده‌های شما را چطور رمزگذاری می‌کند. «auto» گزینه‌ی مناسب دستگاه شما را انتخاب می‌کند.",
    "Leave it on auto unless your provider says otherwise.":
        "مگر ارائه‌دهنده چیز دیگری گفته باشد، روی auto بگذارید.",
    "The encryption method Shadowsocks uses. It must match the server's exactly.":
        "روش رمزگذاری Shadowsocks. باید دقیقاً با سرور یکی باشد.",
    "Pick the same one your server uses, or nothing will load.":
        "همان را بزنید که سرورتان دارد، وگرنه هیچ سایتی باز نمی‌شود.",
    "VLESS's own encryption setting. It is almost always none.":
        "تنظیم رمزگذاری خودِ VLESS. تقریباً همیشه none است.",
    "Leave it as none unless your provider gave you a long string to put here.":
        "مگر ارائه‌دهنده یک رشته‌ی بلند برای اینجا داده باشد، روی none بگذارید.",
    "An optional speed-up mode for VLESS over TLS or Reality, such as xtls-rprx-vision. It must match the server.":
        "حالت اختیاری برای سریع‌تر شدن VLESS روی TLS یا Reality، مثل xtls-rprx-vision. باید با سرور یکی باشد.",
    "Your link says flow=xtls-rprx-vision? Type it here.":
        "توی لینکتان flow=xtls-rprx-vision نوشته؟ همان را اینجا بنویسید.",
    "How data travels to the server: tcp, ws (WebSocket), grpc, xhttp and so on. It must match the server.":
        "داده چطور به سرور می‌رسد: tcp، ws (وب‌سوکت)، grpc، xhttp و غیره. باید با سرور یکی باشد.",
    "A server behind a CDN usually uses ws.":
        "سروری که پشت CDN است معمولاً ws دارد.",
    "The protection layer: none, tls, or reality (looks like a real website).":
        "لایه‌ی محافظ: none، tls یا reality (که شبیه یک سایت واقعی دیده می‌شود).",
    "Your provider mentions Reality? Pick reality.":
        "ارائه‌دهنده اسمی از Reality برده؟ reality را انتخاب کنید.",
    "The website name shown while the secure connection starts (SNI). For Reality, it is the site being imitated.":
        "نام سایتی که موقع شروع اتصال امن نشان داده می‌شود (SNI). در Reality همان سایتی است که تقلید می‌شود.",
    "Copy the sni= value from your link.":
        "مقدار sni= را از لینکتان کپی کنید.",
    "Which browser's handshake style to imitate, such as chrome or firefox. Empty uses the default from Settings.":
        "شروع اتصال را شبیه کدام مرورگر کنم؟ مثلاً chrome یا firefox. اگر خالی بماند، پیش‌فرضِ تنظیمات به کار می‌رود.",
    "chrome blends in with most traffic.":
        "chrome با بیشتر ترافیک‌ها قاطی می‌شود.",
    "The web protocols offered during the handshake, such as h2 or http/1.1. The server must accept them.":
        "پروتکل‌های وبی که موقع شروع اتصال پیشنهاد می‌شوند، مثل h2 یا http/1.1. سرور باید آن‌ها را بپذیرد.",
    "h2,http/1.1 is a safe pair.":
        "h2,http/1.1 یک جفت امن است.",
    "Reality short ID: a short code from your provider that proves you may connect.":
        "شناسه‌ی کوتاه Reality: یک کد کوتاه از ارائه‌دهنده که نشان می‌دهد اجازه‌ی اتصال دارید.",
    "Paste the sid= value from your link.":
        "مقدار sid= را از لینکتان بچسبانید.",
    "Reality spiderX: an optional path used while imitating a site.":
        "spiderX در Reality: یک مسیر اختیاری که موقع تقلید یک سایت استفاده می‌شود.",
    "Usually a single / or empty.":
        "معمولاً فقط یک / یا خالی.",
    "Reality ML-DSA-65 verify key: the server's post-quantum public key, if it has one.":
        "کلید تأیید ML-DSA-65 در Reality: کلید عمومیِ پساکوانتومیِ سرور، اگر داشته باشد.",
    "Only fill this in when your provider hands you one.":
        "فقط وقتی پرش کنید که ارائه‌دهنده یکی به شما داده باشد.",
    "The URL path for WebSocket, HTTP or xhttp connections. It must match the server.":
        "مسیر URL برای اتصال‌های WebSocket، HTTP یا xhttp. باید با سرور یکی باشد.",
    "/ws or /api/v1, as in your link.":
        "/ws یا /api/v1، همان‌طور که در لینکتان است.",
    "The Host header sent with web-style connections. Often the same as the SNI.":
        "هدر Host که همراه اتصال‌های وب‌مانند فرستاده می‌شود. اغلب با SNI یکی است.",
    "Going through a CDN? Put your domain here.":
        "از CDN رد می‌شوید؟ دامنه‌ی خودتان را اینجا بگذارید.",
    "The gRPC service name. It must match the server.":
        "نام سرویس gRPC. باید با سرور یکی باشد.",
    "Copy the serviceName from your link.":
        "مقدار serviceName را از لینکتان کپی کنید.",
    "The SHA-256 fingerprint of the server's certificate, 64 hex characters. When set, only that certificate is trusted, even a self-made one.":
        "اثر انگشت SHA-256 گواهی سرور، 64 نویسه‌ی هگز. اگر پر شود فقط همان گواهی قبول می‌شود، حتی اگر خودساخته باشد.",
    "Pin it when your own server uses a self-signed certificate.":
        "وقتی سرور خودتان گواهی خودامضا دارد، همین را بگذارید.",
    "The password for Hysteria2's salamander obfuscation, which scrambles packets. It must match the server; empty means none.":
        "رمز مبهم‌سازی salamander در Hysteria2 که بسته‌ها را درهم می‌ریزد. باید با سرور یکی باشد؛ خالی یعنی بدون آن.",
    "Your provider's config says obfs: salamander? The password goes here.":
        "در پیکربندی ارائه‌دهنده obfs: salamander نوشته؟ رمزش را اینجا بگذارید.",
    "The address this device gets inside the WireGuard tunnel, such as 10.0.0.2/32. It comes from your provider's config.":
        "آدرسی که این دستگاه داخل تونل WireGuard می‌گیرد، مثل 10.0.0.2/32. از پیکربندی ارائه‌دهنده می‌آید.",
    "Copy the Address line of the WireGuard config.":
        "خط Address را از پیکربندی WireGuard کپی کنید.",
    "An optional extra shared secret. Only needed when your WireGuard config has a PresharedKey.":
        "یک رمز مشترک اضافه که اختیاری است. فقط وقتی لازم است که پیکربندی WireGuard شما PresharedKey داشته باشد.",
    "No PresharedKey in the config? Leave it empty.":
        "در پیکربندی PresharedKey نیست؟ خالی بگذارید.",
    "Three numbers some WireGuard services, like Cloudflare WARP, need, written as 12,34,56.":
        "سه عدد که بعضی سرویس‌های WireGuard، مثل Cloudflare WARP، لازم دارند و به شکل 12,34,56 نوشته می‌شوند.",
    "Your config lists Reserved = 12,34,56? Copy it.":
        "در پیکربندی‌تان Reserved = 12,34,56 نوشته؟ همان را کپی کنید.",
    "Pages stall? Try 1280.":
        "صفحه‌ها گیر می‌کنند؟ 1280 را امتحان کنید.",
    "Seconds between small \"still here\" messages that stop routers from forgetting the tunnel. 0 turns them off.":
        "فاصله‌ی ثانیه‌ای پیام‌های کوچکِ «من هنوز اینجا هستم» که جلوی فراموش شدن تونل در روترها را می‌گیرد. صفر یعنی خاموش.",
    "25 is the usual choice behind a home router.":
        "پشت روتر خانگی معمولاً 25 انتخاب خوبی است.",
    "Dresses plain TCP traffic up as ordinary web requests when set to http. Leave it empty or none for no disguise.":
        "اگر روی http باشد، ترافیک TCP ساده شبیه درخواست‌های معمولی وب می‌شود. خالی یا none یعنی بدون ظاهرسازی.",
    "Your provider's link says headerType=http? Type http.":
        "در لینک ارائه‌دهنده headerType=http نوشته؟ http را بنویسید.",
    "The xhttp style, such as auto, packet-up, stream-up or stream-one. Leave empty unless your provider gives one.":
        "سبک xhttp، مثل auto، packet-up، stream-up یا stream-one. مگر ارائه‌دهنده گفته باشد، خالی بگذارید.",
    "Copy the mode= value from your link.":
        "مقدار mode= را از لینکتان کپی کنید.",
    "Extra xhttp settings written as a JSON object. For advanced setups.":
        "تنظیمات اضافه‌ی xhttp به شکل یک شیء JSON. برای پیکربندی‌های پیشرفته.",
    "Paste the extra block your provider's link carries.":
        "بخش اضافه‌ای را که لینک ارائه‌دهنده دارد همین‌جا بچسبانید.",
    "How many connections xhttp may open to this server at once. Raise it when each connection is slow on its own but several together are fast. Too many can look unusual to the network.":
        "xhttp هم‌زمان چند اتصال می‌تواند به این سرور باز کند. اگر هر اتصال به‌تنهایی کند است ولی چند اتصال با هم سریع‌اند، این عدد را بالا ببرید. عدد خیلی بزرگ ممکن است برای شبکه غیرعادی به نظر برسد.",
    "Each connection is slow on its own? Try 8 or 16.":
        "هر اتصال به‌تنهایی کند است؟ 8 یا 16 را امتحان کنید.",
    "An Encrypted Client Hello config: hides the website name in the handshake when the server supports it.":
        "پیکربندی Encrypted Client Hello: اگر سرور پشتیبانی کند، نام سایت را در شروع اتصال پنهان می‌کند.",
    "Only fill this in when your provider supplied an ECH string.":
        "فقط وقتی پرش کنید که ارائه‌دهنده رشته‌ی ECH داده باشد.",
    "The certificate name to check, when it differs from the address you connect to.":
        "نامی که باید در گواهی بررسی شود، وقتی با آدرسی که به آن وصل می‌شوید فرق دارد.",
    "The certificate is for a domain, but you connect by IP.":
        "گواهی برای یک دامنه است ولی شما با IP وصل می‌شوید.",
    "Port hopping: a range or list of ports Hysteria2 jumps between to dodge blocking.":
        "پرش پورت: یک بازه یا فهرست از پورت‌ها که Hysteria2 بینشان می‌پرد تا مسدود نشود.",
    "20000-30000 lets it use any port in that range.":
        "20000-30000 یعنی هر پورتی در این بازه.",
    "A shorter interval hops more often, which is harder to block.":
        "فاصله‌ی کوتاه‌تر یعنی پرش بیشتر، و مسدود کردنش سخت‌تر.",
    "Your line uploads at 50 Mbit/s? Enter 50.":
        "خط شما 50 مگابیت بر ثانیه آپلود دارد؟ 50 را بنویسید.",
    "Your line downloads at 200 Mbit/s? Enter 200.":
        "خط شما 200 مگابیت بر ثانیه دانلود دارد؟ 200 را بنویسید.",
    "Example:":
        "مثلاً:",
    "The everyday rules: a few switches for ads, your local network and your country's sites. Edit them on the Routing page.":
        "قوانین روزمره: چند کلید برای تبلیغات، شبکه‌ی محلی و سایت‌های کشور خودتان. از صفحه‌ی مسیریابی ویرایششان کنید.",
    "Good for most days; keep it unless you need something special.":
        "برای بیشتر روزها خوب است؛ مگر کار خاصی داشته باشید، همین را نگه دارید.",
    "Uses the rules in this set of yours instead of the Simple switches. Edit it on the Routing page.":
        "به جای کلیدهای «ساده» از قوانین همین مجموعه‌ی خودتان استفاده می‌کند. از صفحه‌ی مسیریابی ویرایشش کنید.",
    "Pick your movie-night set, then switch back when the credits roll.":
        "مجموعه‌ی «شب فیلم» را بزنید و بعد از تیتراژ پایانی برگردید.",
    "Picks the rules that decide which sites use the tunnel and which go straight out. Simple covers the usual cases; your own rule sets are listed here too.":
        "قوانینی را انتخاب می‌کند که تعیین می‌کنند کدام سایت‌ها از تونل بروند و کدام مستقیم. «ساده» برای معمولی‌ترین حالت‌هاست؛ مجموعه‌های خودتان هم اینجا فهرست می‌شوند.",
    "Switch to your \"Work\" set on office days and back to Simple at home.":
        "روزهای اداری مجموعه‌ی «کار» را بگذارید و در خانه به «ساده» برگردید.",
    "Cuts the start of every secure connection into small pieces so filters can't recognise it. Takes effect when you reconnect.":
        "ابتدای هر اتصال امن را تکه‌تکه می‌کند تا فیلتر نتواند تشخیصش بدهد. بعد از اتصال دوباره اعمال می‌شود.",
    "Servers connect but pages just spin? Switch this on and reconnect.":
        "سرور وصل می‌شود ولی صفحه‌ها فقط می‌چرخند؟ این را روشن کنید و دوباره وصل شوید.",
    "Lets your computer's update and background-report traffic skip the tunnel, so it stops using up the server's data. Those downloads use your normal internet instead.":
        "ترافیک به‌روزرسانی و گزارش پس‌زمینه‌ی کامپیوترتان را از تونل رد نمی‌کند تا حجم سرور را نخورد. آن دانلودها از اینترنت معمولی شما مصرف می‌شوند.",
    "On a server with a monthly data cap, stop Windows updates from eating your gigabytes.":
        "اگر سرورتان حجم ماهانه دارد، نگذارید ویندوز با به‌روزرسانی‌ها گیگابایت‌هایتان را بخورد.",
    "Shows only the servers whose name or address contains what you type. Test works on just the ones shown.":
        "فقط سرورهایی را نشان می‌دهد که نام یا آدرسشان چیزی را که تایپ می‌کنید داشته باشد. «تست» هم فقط روی همین‌ها کار می‌کند.",
    "Type \"de\" to see only your German servers.":
        "«de» را بنویسید تا فقط سرورهای آلمان را ببینید.",
    "Collects the network details the tunnel relies on: server ping, DNS, routes and the latest log lines.":
        "جزئیات شبکه‌ای را که تونل به آن‌ها تکیه دارد جمع می‌کند: پینگ سرور، DNS، مسیرها و آخرین خط‌های لاگ.",
    "Asking for help? Paste this output along with your question.":
        "کمک می‌خواهید؟ این خروجی را همراه سؤالتان بفرستید.",
    "Everything Xray reports, as it happens.":
        "هر چیزی که Xray گزارش می‌دهد، همان لحظه که اتفاق می‌افتد.",
    "Watch it while you connect to see exactly where it stops.":
        "موقع وصل شدن نگاهش کنید تا ببینید دقیقاً کجا گیر می‌کند.",
    "Quick checks: ping, delay and speed.":
        "بررسی‌های سریع: پینگ، تأخیر و سرعت.",
    "Is the slow part the server or your Wi-Fi? Find out in seconds.":
        "مشکل از سرور است یا وای‌فای شما؟ در چند ثانیه می‌فهمید.",
    "The connection's technical details in one place.":
        "جزئیات فنی اتصال، همه در یک جا.",
    "Handy to copy when someone asks \"what does it say?\".":
        "وقتی کسی می‌پرسد «چی نوشته؟» کپی کردنش به کار می‌آید.",
    "The DNS servers that turn website names into addresses, tried in order. Leave it empty to keep the built-in ones.":
        "سرورهای DNS که اسم سایت‌ها را به آدرس تبدیل می‌کنند، به ترتیب امتحان می‌شوند. خالی بگذارید تا همان‌های داخلی برنامه به کار بروند.",
    "Put your favourite first and a backup on the next line.":
        "محبوب‌ترینتان را اول بگذارید و یک پشتیبان در خط بعدی.",
    "Which kinds of address to ask for. UseIPv4 is the safe pick here, because the tunnel can't carry IPv6 and an IPv6 answer would bypass it.":
        "چه نوع آدرسی خواسته شود. UseIPv4 انتخاب امن اینجاست، چون تونل IPv6 را نمی‌برد و جواب IPv6 از تونل رد نمی‌شود.",
    "Sites load on some pages and not others? Try UseIPv4.":
        "بعضی صفحه‌ها باز می‌شوند و بعضی نه؟ UseIPv4 را امتحان کنید.",
    "Fixed answers for names you choose, one per line, written as name = address. They win over any DNS server.":
        "جواب‌های ثابت برای اسم‌هایی که خودتان تعیین می‌کنید، هر خط یکی و به شکل «اسم = آدرس». بر هر سرور DNS اولویت دارند.",
    "Point your home server's name straight at its address.":
        "اسم سرور خانگی‌تان را مستقیم به آدرسش وصل کنید.",
    "DNS servers used only for sites your routing sends direct, so local sites resolve to local addresses.":
        "سرورهای DNS که فقط برای سایت‌هایی به کار می‌روند که مسیریابی مستقیم می‌فرستدشان، تا سایت‌های داخلی به آدرس داخلی برسند.",
    "Your country's sites open faster when a local DNS answers for them.":
        "وقتی یک DNS داخلی جواب بدهد، سایت‌های کشور خودتان سریع‌تر باز می‌شوند.",
    "Clears the domestic DNS, so direct sites use the main list above.":
        "DNS داخلی را خالی می‌کند تا سایت‌های مستقیم از فهرست اصلی بالا استفاده کنند.",
    "Switch it off if a local DNS gives you wrong answers.":
        "اگر یک DNS داخلی جواب‌های غلط می‌دهد، خاموشش کنید.",
    "Sends the DNS questions for sites that use the tunnel through the tunnel too, so your provider can't see or alter them.":
        "پرس‌وجوی DNS سایت‌هایی را که از تونل می‌روند هم از تونل می‌فرستد، تا ارائه‌دهنده‌ی اینترنتتان نتواند ببیندشان یا دستکاری‌شان کند.",
    "Your ISP redirects blocked sites to a warning page? This stops that.":
        "اینترنتتان سایت‌های فیلتر شده را به یک صفحه‌ی هشدار می‌فرستد؟ این جلویش را می‌گیرد.",
    "Asks all the DNS servers at once and takes the first answer, instead of one after another.":
        "از همه‌ی سرورهای DNS هم‌زمان می‌پرسد و اولین جواب را برمی‌دارد، نه یکی‌یکی.",
    "A slow first server stops holding up every page.":
        "اگر سرور اولی کند باشد، دیگر همه‌ی صفحه‌ها منتظرش نمی‌مانند.",
    "Lets Xray reuse a recently expired answer while it fetches a fresh one in the background.":
        "به Xray اجازه می‌دهد جواب تازه‌منقضی‌شده را دوباره به کار ببرد، تا جواب جدید در پس‌زمینه برسد.",
    "Pages start instantly even when the DNS server is slow today.":
        "حتی وقتی امروز سرور DNS کند است، صفحه‌ها فوری شروع می‌شوند.",
    "Your own Xray DNS configuration in JSON. When filled in, it replaces every other DNS setting on this page.":
        "پیکربندی DNS خودتان به شکل JSON برای Xray. اگر پر شود، همه‌ی تنظیمات دیگر DNS این صفحه را کنار می‌زند.",
    "For experts: paste a config someone else tested.":
        "برای حرفه‌ای‌ها: پیکربندی‌ای را که یکی دیگر امتحان کرده بچسبانید.",
    "Shows the rarely needed DNS options.":
        "گزینه‌های DNS را که کمتر لازم می‌شوند نشان می‌دهد.",
    "Skip it until a guide tells you otherwise.":
        "مگر راهنمایی بگوید، سراغش نروید.",
    "Throws away your unsaved edits and goes back to the saved DNS settings.":
        "تغییرات ذخیره‌نشده‌تان را دور می‌ریزد و به تنظیمات DNS ذخیره‌شده برمی‌گردد.",
    "Typed something odd? Revert and start clean.":
        "چیز عجیبی تایپ کردید؟ بازگردانی کنید و از نو شروع کنید.",
    "Checks and saves your DNS settings. If you are connected, reconnect afterwards to use them.":
        "تنظیمات DNS را بررسی و ذخیره می‌کند. اگر وصل هستید، بعدش دوباره وصل شوید تا اعمال شود.",
    "Nothing changes until you press this.":
        "تا این را نزنید هیچ چیز عوض نمی‌شود.",
    "Fills the list below with {name}'s servers. You still need to press Apply.":
        "فهرست پایین را با سرورهای {name} پر می‌کند. هنوز باید «اعمال» را بزنید.",
    "No idea which DNS to trust? Start with a well-known one.":
        "نمی‌دانید به کدام DNS اعتماد کنید؟ با یکی از معروف‌ها شروع کنید.",
    "Fills the domestic DNS with {name}'s addresses. You still need to press Apply.":
        "DNS داخلی را با آدرس‌های {name} پر می‌کند. هنوز باید «اعمال» را بزنید.",
    "A well-known DNS service for sites inside Iran.":
        "یک سرویس DNS شناخته‌شده برای سایت‌های داخل ایران.",
    "What the rule looks for: domains, addresses, ports and so on. Rules are checked from the top, and the first match wins.":
        "قانون دنبال چه می‌گردد: دامنه، آدرس، پورت و غیره. قانون‌ها از بالا به پایین بررسی می‌شوند و اولین موردِ منطبق برنده است.",
    "Put the specific rules above the broad ones.":
        "قانون‌های دقیق را بالاتر از قانون‌های کلی بگذارید.",
    "Tick a rule to use it; untick to keep it without applying it.":
        "تیک بزنید تا قانون به کار برود؛ تیک را بردارید تا بدون اعمال شدن نگه داشته شود.",
    "Pause the streaming rule for a week without losing it.":
        "قانون استریم را یک هفته کنار بگذارید، بی‌آنکه از دستش بدهید.",
    "Your own note about what the rule is for.":
        "یادداشت خودتان درباره‌ی اینکه این قانون برای چیست.",
    "\"Banks stay direct\" beats a rule you can't remember.":
        "«بانک‌ها مستقیم» از قانونی که یادتان نمی‌آید بهتر است.",
    "What happens to traffic that matches: Proxy goes through the tunnel, Direct goes straight out, Block is dropped.":
        "برای ترافیکِ منطبق چه اتفاقی بیفتد: «پروکسی» از تونل می‌رود، «مستقیم» بدون تونل بیرون می‌رود و «مسدود» دور ریخته می‌شود.",
    "Block a tracker, send your own country's sites direct.":
        "یک ردیاب را مسدود کنید و سایت‌های کشور خودتان را مستقیم بفرستید.",
    "Which rules are in charge: Simple, or one of your own rule sets. It's the same choice as the Routing button in the toolbar.":
        "کدام قوانین حاکم باشند: «ساده» یا یکی از مجموعه‌های خودتان. همان انتخابِ دکمه‌ی مسیریابی در نوار بالاست.",
    "Keep a \"Work\" set for office days and flip back to Simple at home.":
        "برای روزهای اداری یک مجموعه‌ی «کار» داشته باشید و در خانه به «ساده» برگردید.",
    "Throws away your unsaved edits and goes back to the saved routing.":
        "تغییرات ذخیره‌نشده را دور می‌ریزد و به مسیریابی ذخیره‌شده برمی‌گردد.",
    "Changed your mind halfway through? Revert and start clean.":
        "وسط کار نظرتان عوض شد؟ بازگردانی کنید و تمیز شروع کنید.",
    "Saves your routing changes. If you are connected, reconnect afterwards to use them.":
        "تغییرات مسیریابی را ذخیره می‌کند. اگر وصل هستید، بعدش دوباره وصل شوید تا اعمال شود.",
    "Edit as much as you like; nothing changes until you press this.":
        "هر قدر دلتان می‌خواهد ویرایش کنید؛ تا این را نزنید چیزی عوض نمی‌شود.",
    "Blocks known ad and tracker domains, so they never load.":
        "دامنه‌های شناخته‌شده‌ی تبلیغات و ردیاب‌ها را مسدود می‌کند تا اصلاً بارگیری نشوند.",
    "Fewer banners, and pages feel lighter.":
        "بنر کمتر، و صفحه‌ها سبک‌تر.",
    "Keeps addresses on your own network, like 192.168.x.x, out of the tunnel.":
        "آدرس‌های شبکه‌ی خودتان، مثل 192.168.x.x، را از تونل بیرون نگه می‌دارد.",
    "Your printer and home router stay reachable while you're connected.":
        "چاپگر و مودم خانه‌تان وقتی وصلید هم در دسترس می‌مانند.",
    "Iranian websites and IP addresses connect directly instead of through the tunnel.":
        "سایت‌ها و آدرس‌های IP ایرانی به‌جای رفتن از تونل مستقیم وصل می‌شوند.",
    "Your bank's site loads as usual while everything else is tunnelled.":
        "سایت بانکتان مثل همیشه باز می‌شود و بقیه از تونل می‌روند.",
    "Russian websites and IP addresses connect directly instead of through the tunnel.":
        "سایت‌ها و آدرس‌های IP روسی به‌جای رفتن از تونل مستقیم وصل می‌شوند.",
    "Local delivery and banking apps keep working like they always did.":
        "برنامه‌های محلی مثل پیک و بانک همان‌طور که همیشه کار می‌کردند کار می‌کنند.",
    "Chinese websites and IP addresses connect directly instead of through the tunnel.":
        "سایت‌ها و آدرس‌های IP چینی به‌جای رفتن از تونل مستقیم وصل می‌شوند.",
    "Local video apps keep loading at full speed.":
        "برنامه‌های ویدیوی محلی با تمام سرعت بارگیری می‌شوند.",
    "Websites that skip the tunnel, one per line. A plain name like example.com also covers its subdomains; groups such as geosite:google work too.":
        "سایت‌هایی که از تونل نمی‌روند، هر خط یکی. یک اسم ساده مثل example.com زیردامنه‌هایش را هم می‌گیرد؛ گروه‌هایی مثل geosite:google هم جواب می‌دهند.",
    "Add your university's site so its library login sees your real address.":
        "سایت دانشگاهتان را اضافه کنید تا ورود به کتابخانه‌اش آدرس واقعی شما را ببیند.",
    "Addresses or ranges that skip the tunnel, one per line. 10.0.0.0/8 covers a whole range at once.":
        "آدرس‌ها یا بازه‌هایی که از تونل نمی‌روند، هر خط یکی. 10.0.0.0/8 یک بازه‌ی کامل را یک‌جا می‌گیرد.",
    "Add your NAS's range so file copies don't crawl through a server abroad.":
        "بازه‌ی NAS خودتان را اضافه کنید تا کپی فایل‌ها از یک سرور آن سر دنیا سینه‌خیز نرود.",
    "Websites to send through the tunnel, one per line. Anything a direct rule above also catches still goes direct.":
        "سایت‌هایی که باید از تونل بروند، هر خط یکی. هر چیزی که یکی از قانون‌های مستقیمِ بالا هم بگیردش، باز مستقیم می‌رود.",
    "List streaming.example.com here to spell out that it should always use the tunnel.":
        "streaming.example.com را اینجا بنویسید تا معلوم باشد همیشه باید از تونل برود.",
    "Your rule sets. Click one to edit it; the active one is chosen at the top of the page.":
        "مجموعه‌قوانین شما. روی یکی کلیک کنید تا ویرایشش کنید؛ مجموعه‌ی فعال بالای صفحه انتخاب می‌شود.",
    "Keep one set per situation and switch with a click.":
        "برای هر موقعیت یک مجموعه داشته باشید و با یک کلیک جابه‌جا شوید.",
    "A blank set; you add every rule yourself.":
        "یک مجموعه‌ی خالی؛ هر قانون را خودتان اضافه می‌کنید.",
    "Start from scratch when you know exactly what you want.":
        "وقتی دقیقاً می‌دانید چه می‌خواهید، از صفر شروع کنید.",
    "Sends everything through the tunnel, except your own local network.":
        "همه‌چیز را از تونل می‌فرستد، به‌جز شبکه‌ی محلی خودتان.",
    "When you want no exceptions at all.":
        "وقتی اصلاً استثنا نمی‌خواهید.",
    "Starts with the same rules the Simple switches make right now.":
        "با همان قانون‌هایی شروع می‌کند که کلیدهای «ساده» همین الان می‌سازند.",
    "Begin from what you have, then add a few special cases.":
        "از چیزی که دارید شروع کنید و چند مورد خاص اضافه کنید.",
    "Downloads a ready-made rule set for Iran from the Chocolate4U project. Needs an internet connection.":
        "یک مجموعه‌ی قوانین آماده برای ایران از پروژه‌ی Chocolate4U دانلود می‌کند. اینترنت لازم دارد.",
    "Iranian sites go direct without you writing a single rule.":
        "سایت‌های ایرانی مستقیم می‌روند، بدون اینکه یک قانون هم بنویسید.",
    "Creates a new rule set from a template.":
        "یک مجموعه‌ی قوانین تازه از روی یک الگو می‌سازد.",
    "Make a \"Movie night\" set in a few clicks.":
        "در چند کلیک یک مجموعه‌ی «شب فیلم» بسازید.",
    "Makes a copy of the selected set.":
        "از مجموعه‌ی انتخاب‌شده یک نسخه می‌سازد.",
    "Try risky changes on a copy and keep the original safe.":
        "تغییرهای پرریسک را روی نسخه‌ی کپی امتحان کنید و اصلی سالم بماند.",
    "Removes the selected rule set.":
        "مجموعه‌ی قوانین انتخاب‌شده را حذف می‌کند.",
    "Clear out the sets you stopped using.":
        "مجموعه‌هایی را که دیگر استفاده نمی‌کنید پاک کنید.",
    "Loads rule sets from a file on your computer.":
        "مجموعه‌های قوانین را از یک فایل روی کامپیوترتان بارگیری می‌کند.",
    "A friend sent you their rules as a file.":
        "دوستتان قانون‌هایش را به‌صورت فایل فرستاده.",
    "Loads rule sets from text you just copied.":
        "مجموعه‌های قوانین را از متنی که همین الان کپی کرده‌اید بارگیری می‌کند.",
    "Copy rules from a chat message, then import them.":
        "قانون‌ها را از یک پیام چت کپی کنید و وارد کنید.",
    "Downloads rule sets from a web address.":
        "مجموعه‌های قوانین را از یک آدرس اینترنتی دانلود می‌کند.",
    "A community list published online? Paste its link.":
        "یک فهرست انجمنی آنلاین منتشر شده؟ لینکش را بچسبانید.",
    "Brings in rule sets made elsewhere.":
        "مجموعه‌های قوانینِی را که جای دیگری ساخته شده وارد می‌کند.",
    "Borrow a tested set instead of writing one.":
        "به‌جای نوشتن، یک مجموعه‌ی امتحان‌شده قرض بگیرید.",
    "Saves the selected set to a file.":
        "مجموعه‌ی انتخاب‌شده را در یک فایل ذخیره می‌کند.",
    "Keep a backup before experimenting.":
        "پیش از آزمایش کردن، یک نسخه‌ی پشتیبان نگه دارید.",
    "Copies the selected set as text you can paste anywhere.":
        "مجموعه‌ی انتخاب‌شده را به شکل متنی کپی می‌کند که هر جا بشود چسباند.",
    "Send your rules to a friend in one message.":
        "قانون‌هایتان را با یک پیام برای دوستتان بفرستید.",
    "Shares the selected rule set with others or saves a copy.":
        "مجموعه‌ی انتخاب‌شده را با دیگران به اشتراک می‌گذارد یا یک نسخه‌اش را ذخیره می‌کند.",
    "Give your setup to someone who just installed sushTun.":
        "تنظیمات خودتان را به کسی بدهید که تازه sushTun را نصب کرده.",
    "The name this set has in the lists.":
        "نامی که این مجموعه در فهرست‌ها دارد.",
    "\"Work\" is easier to find than \"New set 3\".":
        "«کار» از «مجموعه‌ی جدید 3» راحت‌تر پیدا می‌شود.",
    "The rules of this set, checked from the top. The first one that matches decides. Double-click a rule to edit it.":
        "قانون‌های این مجموعه، از بالا به پایین بررسی می‌شوند. اولین موردِ منطبق تصمیم می‌گیرد. برای ویرایش یک قانون روی آن دوبار کلیک کنید.",
    "Block ads first, send local sites direct, tunnel the rest.":
        "اول تبلیغات را مسدود کنید، بعد سایت‌های محلی را مستقیم بفرستید، و بقیه از تونل.",
    "Writes a new rule for this set.":
        "یک قانون تازه برای این مجموعه می‌نویسد.",
    "Send a streaming site through the tunnel.":
        "یک سایت استریم را از تونل بفرستید.",
    "Changes the selected rule.":
        "قانون انتخاب‌شده را تغییر می‌دهد.",
    "Add one more domain to a rule you already made.":
        "یک دامنه‌ی دیگر به قانونی که قبلاً ساخته‌اید اضافه کنید.",
    "Removes the selected rule.":
        "قانون انتخاب‌شده را حذف می‌کند.",
    "That rule that never mattered? Gone.":
        "آن قانونی که هیچ‌وقت به درد نخورد؟ حذف.",
    "Moves the selected rule up. Higher rules are checked first.":
        "قانون انتخاب‌شده را بالا می‌برد. قانون‌های بالاتر زودتر بررسی می‌شوند.",
    "Put \"block ads\" above \"allow everything\".":
        "«مسدود کردن تبلیغات» را بالاتر از «اجازه به همه‌چیز» بگذارید.",
    "Moves the selected rule down. Lower rules are checked later.":
        "قانون انتخاب‌شده را پایین می‌برد. قانون‌های پایین‌تر دیرتر بررسی می‌شوند.",
    "Let a general rule wait until the special ones had their turn.":
        "بگذارید قانون کلی صبر کند تا نوبت قانون‌های خاص تمام شود.",
    "How domain names are matched against address rules. Inherit uses the global choice; the others decide when a name is looked up to get its IP.":
        "اینکه اسم دامنه‌ها چطور با قانون‌های آدرسی تطبیق داده شوند. «به ارث بردن» انتخاب کلی را به کار می‌برد؛ بقیه تعیین می‌کنند اسم چه موقع برای پیدا کردن IP جست‌وجو شود.",
    "Leave it on Inherit unless a rule with IP addresses misses its target.":
        "مگر اینکه قانونی که آدرس IP دارد به هدفش نخورد، روی «به ارث بردن» بگذارید.",
    "Shows the rarely needed options.":
        "گزینه‌هایی را که کمتر لازم می‌شوند نشان می‌دهد.",
    "On":
        "روشن",
    "A few easy switches for the usual cases.":
        "چند کلید ساده برای حالت‌های معمول.",
    "Most people never need more than this tab.":
        "بیشتر آدم‌ها هیچ‌وقت بیشتر از این برگه لازم ندارند.",
    "Build your own sets of rules, one rule at a time.":
        "مجموعه‌های قوانینِ خودتان را بسازید، قانون به قانون.",
    "A set for streaming nights, another for work.":
        "یک مجموعه برای شب‌های استریم، یکی برای کار.",
    "Cleanup tools for the server list.":
        "ابزارهای پاکسازی برای فهرست سرورها.",
    "Tidy up after a big import in two clicks.":
        "بعد از یک ورود حجیم، با دو کلیک مرتب کنید.",
    "Changes this subscription's name, address, update schedule and filter.":
        "نام، آدرس، برنامه‌ی به‌روزرسانی و فیلتر این اشتراک را تغییر می‌دهد.",
    "Provider moved to a new address? Paste it here.":
        "ارائه‌دهنده آدرس جدید گرفته؟ همین‌جا بچسبانید.",
    "Downloads this subscription's server list again right now.":
        "فهرست سرورهای این اشتراک را همین الان دوباره دانلود می‌کند.",
    "New servers announced? Don't wait for the schedule.":
        "سرور تازه اعلام شده؟ منتظر برنامه نمانید.",
    "Removes this subscription and the servers it brought. You are asked first.":
        "این اشتراک و سرورهایی را که آورده حذف می‌کند. اول از شما می‌پرسد.",
    "Cancelled with that provider? Clear out their servers in one go.":
        "اشتراکتان با آن ارائه‌دهنده تمام شده؟ سرورهایش را یک‌جا پاک کنید.",
    "Downloads every enabled subscription again right now.":
        "همه‌ی اشتراک‌های فعال را همین الان دوباره دانلود می‌کند.",
    "Monday morning: refresh all your lists in one click.":
        "صبح دوشنبه: همه‌ی فهرست‌هایتان را با یک کلیک تازه کنید.",
    "Adds a subscription: a web address that hands out a list of servers. sushTun downloads it now and keeps it updated.":
        "یک اشتراک اضافه می‌کند: آدرسی اینترنتی که فهرستی از سرورها می‌دهد. sushTun همین الان دانلودش می‌کند و به‌روز نگهش می‌دارد.",
    "Your provider gave you one link instead of fifty? This is where it goes.":
        "ارائه‌دهنده به‌جای پنجاه لینک یک لینک داده؟ جایش اینجاست.",
    "Matches BitTorrent traffic.":
        "ترافیک BitTorrent را می‌گیرد.",
    "Block torrents on a server with a data cap.":
        "روی سروری که حجم دارد، تورنت را مسدود کنید.",
    "Matches plain, unencrypted web traffic.":
        "ترافیک ساده و رمزنشده‌ی وب را می‌گیرد.",
    "Catch the old sites that still don't use HTTPS.":
        "آن سایت‌های قدیمی را که هنوز HTTPS ندارند بگیرید.",
    "Matches encrypted connections, which is nearly all modern web traffic.":
        "اتصال‌های رمزشده را می‌گیرد، که تقریباً همه‌ی ترافیک امروزی وب است.",
    "Catch every secure connection, whatever the website.":
        "هر اتصال امن را بگیرید، هر سایتی که باشد.",
    "Your own note about what this rule is for.":
        "یادداشت خودتان درباره‌ی اینکه این قانون برای چیست.",
    "Traffic that matches goes through the tunnel.":
        "ترافیکِ منطبق از تونل می‌رود.",
    "A site that's blocked where you live.":
        "سایتی که جایی که شما هستید مسدود است.",
    "Traffic that matches skips the tunnel and goes straight out.":
        "ترافیکِ منطبق از تونل نمی‌رود و مستقیم بیرون می‌رود.",
    "Your bank, which dislikes foreign addresses.":
        "بانکتان، که از آدرس‌های خارجی خوشش نمی‌آید.",
    "Traffic that matches is dropped and goes nowhere.":
        "ترافیکِ منطبق دور ریخته می‌شود و به جایی نمی‌رسد.",
    "Ads, trackers, and that one app that phones home.":
        "تبلیغات، ردیاب‌ها، و آن یک برنامه‌ای که مدام به خانه زنگ می‌زند.",
    "Websites to match, one per line. domain:example.com covers a site and its subdomains, full: an exact name, keyword: any name containing a word, geosite: a ready-made group.":
        "سایت‌های موردنظر، هر خط یکی. domain:example.com یک سایت و زیردامنه‌هایش را می‌گیرد، full: یک اسم دقیق، keyword: هر اسمی که فلان کلمه را داشته باشد و geosite: یک گروه آماده.",
    "geosite:google matches Google's whole family of sites.":
        "geosite:google کل خانواده‌ی سایت‌های گوگل را می‌گیرد.",
    "Addresses to match, one per line. A range like 10.0.0.0/8 covers many at once, and geoip:ir covers a whole country.":
        "آدرس‌های موردنظر، هر خط یکی. بازه‌ای مثل 10.0.0.0/8 چندین آدرس را یک‌جا می‌گیرد و geoip:ir کل یک کشور را.",
    "192.168.0.0/16 matches everything on a typical home network.":
        "192.168.0.0/16 همه‌ی دستگاه‌های یک شبکه‌ی خانگی معمولی را می‌گیرد.",
    "Only match traffic going to these ports: one port, a range, or a comma-separated list.":
        "فقط ترافیکی که به این پورت‌ها می‌رود: یک پورت، یک بازه یا فهرستی با ویرگول.",
    "80,443 matches ordinary web browsing.":
        "80,443 گشت‌وگذار معمولی در وب را می‌گیرد.",
    "Only match this kind of traffic. TCP covers most things; UDP covers calls, games and QUIC.":
        "فقط همین نوع ترافیک را بگیرد. TCP بیشتر چیزها را می‌پوشاند؛ UDP تماس‌ها، بازی‌ها و QUIC را.",
    "Leave it on Any unless the rule is only for one of them.":
        "مگر قانون فقط برای یکی از آن‌هاست، روی «هر» بگذارید.",
    "Names of programs to match, one per line, such as firefox. Works on Linux and Windows.":
        "اسم برنامه‌هایی که باید گرفته شوند، هر خط یکی، مثل firefox. روی لینوکس و ویندوز کار می‌کند.",
    "Name your download manager here and choose Direct to keep it off the tunnel.":
        "اسم برنامه‌ی دانلودتان را اینجا بنویسید و «مستقیم» را انتخاب کنید تا از تونل دور بماند.",
    "Shows the rarely needed conditions.":
        "شرط‌هایی را که کمتر لازم می‌شوند نشان می‌دهد.",
    "Skip it for simple rules.":
        "برای قانون‌های ساده سراغش نروید.",
    "The server's protocol, such as vless, vmess or trojan.":
        "پروتکل سرور، مثل vless، vmess یا trojan.",
    "Handy when a provider says \"use a Trojan server\".":
        "وقتی ارائه‌دهنده می‌گوید «یک سرور Trojan بگیرید» به درد می‌خورد.",
    "A dot marks the server Connect will use.":
        "یک نقطه نشان می‌دهد «اتصال» از کدام سرور استفاده می‌کند.",
    "Not sure which one is live? Look for the dot.":
        "مطمئن نیستید کدام یکی فعال است؟ دنبال نقطه بگردید.",
    "The server's name. Double-click a row to edit it.":
        "اسم سرور. برای ویرایش روی یک ردیف دوبار کلیک کنید.",
    "Rename \"server-7\" to \"Berlin, fast\" so you know it next week.":
        "«server-7» را به «برلین، سریع» تغییر بدهید تا هفته‌ی بعد بشناسیدش.",
    "How long the server took to answer in the last test. Lower is better; click the header to sort.":
        "سرور در آخرین تست چقدر طول کشید جواب بدهد. هرچه کمتر بهتر؛ برای مرتب کردن روی عنوان کلیک کنید.",
    "Under 300 ms feels snappy, over 800 ms feels like wading through honey.":
        "زیر 300 میلی‌ثانیه روان است، بالای 800 مثل راه رفتن توی عسل.",
    "How the server's traffic is carried and protected, such as tcp/reality or ws/tls.":
        "ترافیک سرور چطور حمل و محافظت می‌شود، مثل tcp/reality یا ws/tls.",
    "If one transport is blocked on your network, try a server with another.":
        "اگر یک نوع انتقال در شبکه‌ی شما مسدود است، سروری با نوع دیگر را امتحان کنید.",
    "The subscription the server came from, or a dash if you added it yourself.":
        "اشتراکی که سرور از آن آمده، یا یک خط تیره اگر خودتان اضافه‌اش کرده‌اید.",
    "Find every server one provider gave you.":
        "همه‌ی سرورهایی را که یک ارائه‌دهنده به شما داده پیدا کنید.",
    "Active":
        "فعال",
    "The language of the app.":
        "زبان برنامه.",
    "Prefer to read it in فارسی? Change it here.":
        "ترجیح می‌دهید همه‌چیز را به فارسی بخوانید؟ از همین‌جا عوضش کنید.",
    "Everyday basics: how delays are measured, the log level and update checks.":
        "مسائل پایه‌ی روزمره: تأخیر چطور اندازه‌گیری شود، سطح لاگ و بررسی به‌روزرسانی.",
    "Check here whether a newer version is out.":
        "همین‌جا ببینید نسخه‌ی تازه‌ای آمده یا نه.",
    "Tricks that make your traffic harder for filters to spot or slow down.":
        "ترفندهایی که تشخیص یا کند کردن ترافیک شما را برای فیلتر سخت‌تر می‌کنند.",
    "Connected but nothing loads? Start here.":
        "وصل هستید ولی هیچ‌چیز باز نمی‌شود؟ از اینجا شروع کنید.",
    "The proxy port other programs can use, and whether other devices may share it.":
        "پورت پروکسی‌ای که برنامه‌های دیگر می‌توانند استفاده کنند، و اینکه آیا دستگاه‌های دیگر هم می‌توانند از آن استفاده کنند.",
    "Let your phone borrow the tunnel.":
        "بگذارید گوشی‌تان تونل را قرض بگیرد.",
    "The country and website lists that routing relies on, and how they stay fresh.":
        "فهرست‌های کشور و سایت که مسیریابی به آن‌ها تکیه دارد، و اینکه چطور تازه بمانند.",
    "A site is routed wrongly? Update these lists.":
        "یک سایت اشتباه مسیریابی می‌شود؟ این فهرست‌ها را به‌روز کنید.",
    "The name and password of the Wi-Fi hotspot that shares the tunnel.":
        "نام و رمز هات‌اسپات وای‌فایی که تونل را به اشتراک می‌گذارد.",
    "Pick a name your guests will recognise.":
        "اسمی بگذارید که مهمان‌هایتان بشناسند.",
    "What happens when you turn on your computer.":
        "وقتی کامپیوترتان را روشن می‌کنید چه اتفاقی بیفتد.",
    "Have sushTun waiting in the tray before you open a browser.":
        "قبل از اینکه مرورگر را باز کنید، sushTun توی سینی منتظرتان باشد.",
    "Have sushTun waiting in the menu bar before you open a browser.":
        "قبل از اینکه مرورگر را باز کنید، sushTun توی نوار منو منتظرتان باشد.",
    "One local port where each username leaves through a different server.":
        "یک پورت محلی که هر نام کاربری از طریق یک سرور متفاوت بیرون می‌رود.",
    "Two browsers, two countries, at the same time.":
        "دو مرورگر، دو کشور، هم‌زمان.",
    "Local ports that always lead to one fixed address.":
        "پورت‌های محلی که همیشه به یک آدرس ثابت می‌رسند.",
    "Reach your home server's SSH from anywhere.":
        "از هر جا به SSH سرور خانگی‌تان برسید.",
    "Save your servers and settings to a file, or load them back.":
        "سرورها و تنظیماتتان را در یک فایل ذخیره کنید، یا دوباره بارگیری کنید.",
    "Moving to a new computer? Start here.":
        "به کامپیوتر جدید می‌روید؟ از اینجا شروع کنید.",
    "The address the Ping tool contacts to check that the internet itself is reachable.":
        "آدرسی که ابزار «پینگ» برای بررسی در دسترس بودن خودِ اینترنت به آن وصل می‌شود.",
    "Prefer something close to home? Put your ISP's address here.":
        "یک آدرس نزدیک‌تر می‌خواهید؟ آدرس ISP خودتان را بگذارید.",
    "Comparing your numbers with v2rayN? Keep Round trip.":
        "اعدادتان را با v2rayN مقایسه می‌کنید؟ «رفت‌وبرگشت» را نگه دارید.",
    "How many seconds the Throughput and Baseline tools watch the tunnel before reporting.":
        "ابزارهای «توان عبوری» و «خط پایه» چند ثانیه تونل را زیر نظر بگیرند و بعد گزارش بدهند.",
    "A bursty connection? A longer sample gives a steadier number.":
        "اینترنت‌تان ناپایدار است؟ نمونه‌ی طولانی‌تر عدد پایدارتری می‌دهد.",
    "MTU is the largest packet the tunnel sends. A lower value leaves room for the extra wrapping a tunnel adds; 1420 works almost everywhere.":
        "MTU بزرگ‌ترین بسته‌ای است که تونل می‌فرستد. مقدار کمتر جا برای بسته‌بندی اضافه‌ای که تونل می‌کند باز می‌گذارد؛ 1420 تقریباً همه‌جا خوب جواب می‌دهد.",
    "Small pages load but big ones stall? Try 1380.":
        "صفحه‌های کوچک باز می‌شوند ولی بزرگ‌ها گیر می‌کنند؟ 1380 را امتحان کنید.",
    "How much detail Xray writes to the log. Warning stays quiet; debug is very chatty.":
        "Xray چقدر جزئیات در لاگ بنویسد. «warning» ساکت است؛ «debug» بسیار پرحرف.",
    "Chasing a problem? Raise it for a while, then put it back.":
        "دنبال یک مشکل می‌گردید؟ مدتی بالاترش ببرید و بعد برش گردانید.",
    "Looks for a new sushTun version now and then, and lets you know when there is one.":
        "هر از گاهی دنبال نسخه‌ی تازه‌ی sushTun می‌گردد و اگر باشد خبرتان می‌کند.",
    "Never miss the fix for last week's annoying bug.":
        "حتماً اصلاحیه‌ی باگ آزاردهنده‌ی هفته‌ی پیش را از دست ندهید.",
    "Looks for a new version right now.":
        "همین الان دنبال نسخه‌ی تازه می‌گردد.",
    "Just heard about a release? Don't wait, check.":
        "تازه خبر یک نسخه‌ی جدید را شنیده‌اید؟ صبر نکنید، بررسی کنید.",
    "The version you are running, and a button to check for a newer one.":
        "نسخه‌ای که اجرا می‌کنید، و دکمه‌ای برای بررسی نسخه‌ی جدیدتر.",
    "Handy to mention when you report a problem.":
        "وقتی مشکلی را گزارش می‌دهید ذکرش به کار می‌آید.",
    "Cuts the start of every secure (TLS) connection into small pieces so filters can't recognise it. Works with TLS and Reality servers over TCP.":
        "ابتدای هر اتصال امن (TLS) را تکه‌تکه می‌کند تا فیلتر نتواند تشخیصش بدهد. با سرورهای TLS و Reality روی TCP کار می‌کند.",
    "Servers connect but pages won't load? Try this first.":
        "سرور وصل می‌شود ولی صفحه‌ها باز نمی‌شوند؟ اول این را امتحان کنید.",
    "Which packets to cut up: tlshello is the secure handshake's opening message, or a range like 1-3 for the first few packets.":
        "کدام بسته‌ها تکه شوند: tlshello پیام آغازین اتصال امن است، یا یک بازه مثل 1-3 برای چند بسته‌ی اول.",
    "The default tlshello is right for nearly everyone.":
        "مقدار پیش‌فرض tlshello برای تقریباً همه خوب است.",
    "How big each piece is, in bytes. A range such as 100-200 picks a random size each time.":
        "هر تکه چند بایت باشد. بازه‌ای مثل 100-200 هر بار یک اندازه‌ی تصادفی برمی‌دارد.",
    "Still blocked? Try smaller pieces, like 10-30.":
        "هنوز مسدود است؟ تکه‌های کوچک‌تر را امتحان کنید، مثلاً 10-30.",
    "The pause between pieces, in milliseconds. A range such as 10-20 picks a random pause each time.":
        "مکث بین تکه‌ها، به میلی‌ثانیه. بازه‌ای مثل 10-20 هر بار یک مکث تصادفی برمی‌دارد.",
    "Too slow to connect? Shorten the pause.":
        "وصل شدن خیلی طول می‌کشد؟ مکث را کوتاه‌تر کنید.",
    "The most pieces one message may be cut into. 0 means no limit.":
        "حداکثر تعداد تکه‌هایی که یک پیام می‌تواند به آن‌ها بریده شود. صفر یعنی بدون محدودیت.",
    "Leave it at 0 unless a guide gives you a number.":
        "مگر راهنمایی عددی بدهد، روی صفر بگذارید.",
    "Carries many connections inside one connection to the server, which saves set-up time. It is skipped for servers that use a flow such as Vision, and for xhttp servers, which already do this themselves.":
        "چندین اتصال را داخل یک اتصال به سرور می‌برد و در زمان برقراری صرفه‌جویی می‌کند. برای سرورهایی که flow دارند، مثل Vision، و برای سرورهای xhttp که خودشان همین کار را می‌کنند، کنار گذاشته می‌شود.",
    "Pages with dozens of small files can open noticeably faster.":
        "صفحه‌هایی که ده‌ها فایل کوچک دارند می‌توانند محسوساً سریع‌تر باز شوند.",
    "How many connections may share one tunnel connection.":
        "چند اتصال می‌توانند یک اتصال تونل را با هم استفاده کنند.",
    "Lower it if one slow download holds everything else up.":
        "اگر یک دانلود کند بقیه را معطل می‌کند، کمترش کنید.",
    "The same idea for UDP traffic, such as calls and games: how many UDP sessions share one connection.":
        "همین ایده برای ترافیک UDP، مثل تماس‌ها و بازی‌ها: چند نشست UDP یک اتصال را با هم استفاده کنند.",
    "Voice calls stutter? Try a smaller number.":
        "صدای تماس‌ها قطع‌وصل می‌شود؟ عدد کوچک‌تری را امتحان کنید.",
    "What to do with UDP traffic on port 443 (QUIC, used by HTTP/3): reject it so apps fall back to normal TCP, allow it, or skip the multiplexing for it.":
        "با ترافیک UDP روی پورت 443 (QUIC که HTTP/3 استفاده می‌کند) چه شود: ردش کند تا برنامه‌ها به TCP معمولی برگردند، اجازه بدهد، یا چندگانه‌سازی را برایش کنار بگذارد.",
    "Browsers retry over TCP when it is rejected, which is usually the smoothest.":
        "وقتی رد شود، مرورگرها با TCP دوباره تلاش می‌کنند، که معمولاً روان‌ترین حالت است.",
    "Lets the first data travel with the connection request, saving one back-and-forth when connecting to the server.":
        "اجازه می‌دهد اولین داده همراه درخواست اتصال برود و یک رفت‌وبرگشت موقع وصل شدن به سرور کم شود.",
    "Shaves a little off the wait for every new page.":
        "از انتظار برای هر صفحه‌ی تازه کمی کم می‌کند.",
    "Lets one connection use several network paths at once, such as Wi-Fi and cable, when your system and the server both support it.":
        "یک اتصال می‌تواند هم‌زمان از چند مسیر شبکه، مثل وای‌فای و کابل، استفاده کند، به شرطی که سیستم و سرور هر دو پشتیبانی کنند.",
    "Wi-Fi and a cable both up? If one drops, the connection carries on.":
        "هم وای‌فای وصل است هم کابل؟ اگر یکی قطع شود، اتصال ادامه پیدا می‌کند.",
    "Sends a few random packets before a Hysteria2 connection starts, to blur its first moments. Other server types ignore it.":
        "پیش از شروع اتصال Hysteria2 چند بسته‌ی تصادفی می‌فرستد تا لحظه‌های اول آن محو شود. انواع دیگر سرور نادیده‌اش می‌گیرند.",
    "A Hysteria2 server that gets blocked at the first packet? Try it.":
        "سرور Hysteria2 همان اولین بسته مسدود می‌شود؟ امتحانش کنید.",
    "How big each random packet is, in bytes. A range such as 10-20 picks a random size each time.":
        "هر بسته‌ی تصادفی چند بایت باشد. بازه‌ای مثل 10-20 هر بار یک اندازه‌ی تصادفی برمی‌دارد.",
    "Leave it alone unless a guide suggests a value.":
        "مگر راهنمایی مقداری پیشنهاد کند، دستش نزنید.",
    "The pause after each random packet, in milliseconds. A range such as 10-16 picks a random pause each time.":
        "مکث بعد از هر بسته‌ی تصادفی، به میلی‌ثانیه. بازه‌ای مثل 10-16 هر بار یک مکث تصادفی برمی‌دارد.",
    "Longer pauses make the connection slower to start.":
        "مکث‌های طولانی‌تر شروع اتصال را کندتر می‌کنند.",
    "Opens one local port where the username you log in with decides which of your servers the connection leaves from.":
        "یک پورت محلی باز می‌کند که نام کاربری‌ای که با آن وارد می‌شوید تعیین می‌کند اتصال از کدام یک از سرورهایتان بیرون برود.",
    "Browser A as \"germany\", browser B as \"japan\": two countries at the same time.":
        "مرورگر A با نام «germany» و مرورگر B با «japan»: دو کشور هم‌زمان.",
    "The local port apps connect to for the multi-exit proxy.":
        "پورت محلی‌ای که برنامه‌ها برای پروکسی چندخروجی به آن وصل می‌شوند.",
    "Pick a free one above 1024 if the default is already taken.":
        "اگر پورت پیش‌فرض اشغال است، یک پورت آزاد بالای 1024 بردارید.",
    "The password apps send along with their username. Required, because the username only means something with a login.":
        "رمزی که برنامه‌ها همراه نام کاربری می‌فرستند. الزامی است، چون نام کاربری فقط وقتی معنا دارد که ورود وجود داشته باشد.",
    "Keep the generated one; you'll paste it into your apps anyway.":
        "همان رمز ساخته‌شده را نگه دارید؛ به هر حال باید در برنامه‌هایتان بچسبانیدش.",
    "Shows or hides the password.":
        "رمز را نشان می‌دهد یا پنهان می‌کند.",
    "Peek at it, then hide it again.":
        "یک نگاه بهش بیندازید و دوباره پنهانش کنید.",
    "Adds a username and the server it should use.":
        "یک نام کاربری و سروری را که باید استفاده کند اضافه می‌کند.",
    "Add \"germany\" and pick your Frankfurt server.":
        "«germany» را اضافه کنید و سرور فرانکفورتتان را انتخاب کنید.",
    "The username apps log in with to use this exit.":
        "نام کاربری‌ای که برنامه‌ها برای استفاده از این خروجی با آن وارد می‌شوند.",
    "Something short you will remember, like \"germany\".":
        "چیزی کوتاه که یادتان بماند، مثل «germany».",
    "The server this username's connections leave from.":
        "سروری که اتصال‌های این نام کاربری از آن بیرون می‌روند.",
    "Frankfurt for \"germany\", Tokyo for \"japan\".":
        "فرانکفورت برای «germany»، توکیو برای «japan».",
    "Deletes this username and its server choice.":
        "این نام کاربری و سروری را که برایش انتخاب شده حذف می‌کند.",
    "Retire an exit you no longer use.":
        "خروجی‌ای را که دیگر استفاده نمی‌کنید کنار بگذارید.",
    "The Wi-Fi name other devices see when they look for the hotspot.":
        "اسم وای‌فایی که دستگاه‌های دیگر وقتی دنبال هات‌اسپات می‌گردند می‌بینند.",
    "Something friendly like \"Living room\".":
        "یک اسم دوستانه مثل «اتاق نشیمن».",
    "Makes a new random password. Devices already connected will need the new one next time.":
        "یک رمز تصادفی تازه می‌سازد. دستگاه‌هایی که الان وصل‌اند دفعه‌ی بعد رمز جدید را لازم دارند.",
    "Someone you don't know joined? Change it.":
        "کسی را که نمی‌شناسید وصل شد؟ رمز را عوض کنید.",
    "The password other devices type to join the hotspot. It needs at least 8 characters.":
        "رمزی که دستگاه‌های دیگر برای وصل شدن به هات‌اسپات وارد می‌کنند. دست‌کم 8 نویسه لازم است.",
    "Press New for a random one and read it off to your guests.":
        "«جدید» را بزنید تا رمز تصادفی بگیرید و برای مهمان‌هایتان بخوانیدش.",
    "Check it before reading it out loud.":
        "پیش از خواندنش با صدای بلند، یک نگاه بهش بیندازید.",
    "How the hotspot's Wi-Fi is protected. WPA2 works with nearly every device; WPA3 is newer and stronger but older devices can't join.":
        "وای‌فای هات‌اسپات چطور محافظت شود. WPA2 تقریباً با همه‌ی دستگاه‌ها کار می‌کند؛ WPA3 تازه‌تر و قوی‌تر است ولی دستگاه‌های قدیمی نمی‌توانند وصل شوند.",
    "Old tablet won't connect? Choose WPA2.":
        "تبلت قدیمی وصل نمی‌شود؟ WPA2 را انتخاب کنید.",
    "Which Wi-Fi band the hotspot uses. 2.4 GHz reaches farther; 5 GHz is faster over a short distance.":
        "هات‌اسپات از کدام باند وای‌فای استفاده کند. 2.4 گیگاهرتز بردش بیشتر است؛ 5 گیگاهرتز در فاصله‌ی کم سریع‌تر است.",
    "Phone in the next room? 2.4 GHz. Sitting beside it? 5 GHz.":
        "گوشی در اتاق بغلی است؟ 2.4 گیگاهرتز. کنارش نشسته‌اید؟ 5 گیگاهرتز.",
    "Adds a local port that always leads to one fixed address.":
        "یک پورت محلی اضافه می‌کند که همیشه به یک آدرس ثابت می‌رسد.",
    "Make port 2222 lead to your home server's SSH.":
        "پورت 2222 را به SSH سرور خانگی‌تان وصل کنید.",
    "The port on this computer that apps connect to.":
        "پورتی روی این کامپیوتر که برنامه‌ها به آن وصل می‌شوند.",
    "Connect to localhost:2222 and the forward does the rest.":
        "به localhost:2222 وصل شوید و بقیه‌اش را انتقال پورت انجام می‌دهد.",
    "The address and port the forward leads to, as host:port.":
        "آدرس و پورتی که این انتقال به آن می‌رسد، به شکل host:port.",
    "home.example.com:22 for SSH to your home server.":
        "home.example.com:22 برای SSH به سرور خانگی‌تان.",
    "Whether the connection to the target goes through the tunnel or straight out from your computer.":
        "اتصال به مقصد از تونل برود یا مستقیم از کامپیوتر شما بیرون بزند.",
    "Through the tunnel to reach a server that only your VPN can see.":
        "از تونل، تا به سروری برسید که فقط VPN شما آن را می‌بیند.",
    "Which kind of traffic the forward carries. TCP suits most things such as SSH and websites; UDP suits calls and games.":
        "این انتقال چه نوع ترافیکی را حمل کند. TCP برای بیشتر کارها مثل SSH و وب مناسب است؛ UDP برای تماس‌ها و بازی‌ها.",
    "SSH and web servers use TCP.":
        "SSH و سرورهای وب از TCP استفاده می‌کنند.",
    "Untick to pause this forward without deleting it.":
        "تیک را بردارید تا این انتقال بی‌آنکه حذف شود متوقف شود.",
    "Switch the SSH forward off for the weekend.":
        "انتقال SSH را برای آخر هفته خاموش کنید.",
    "Your phone on the same Wi-Fi can reach it through this computer's address.":
        "گوشی‌تان روی همان وای‌فای از آدرس این کامپیوتر به آن می‌رسد.",
    "Deletes this forward.":
        "این انتقال را حذف می‌کند.",
    "Tidy up forwards you no longer need.":
        "انتقال‌هایی را که دیگر لازم ندارید مرتب کنید.",
    "The local port where programs can reach the tunnel as a SOCKS5 proxy on 127.0.0.1.":
        "پورت محلی‌ای که برنامه‌ها می‌توانند از طریق آن به تونل، به‌عنوان یک پروکسی SOCKS5 روی 127.0.0.1، برسند.",
    "Point a browser or download manager at 127.0.0.1 and this port.":
        "مرورگر یا برنامه‌ی دانلودتان را روی 127.0.0.1 و همین پورت تنظیم کنید.",
    "Lets other devices on your network use this proxy too. Set a user and password below so strangers can't.":
        "اجازه می‌دهد دستگاه‌های دیگر شبکه هم از این پروکسی استفاده کنند. پایین‌تر نام کاربری و رمز بگذارید تا غریبه‌ها نتوانند.",
    "Your phone on the same Wi-Fi can borrow the tunnel.":
        "گوشی‌تان روی همان وای‌فای می‌تواند تونل را قرض بگیرد.",
    "A username that other devices must give. It only counts when a password is set too.":
        "نام کاربری‌ای که دستگاه‌های دیگر باید بدهند. فقط وقتی به حساب می‌آید که رمز هم گذاشته باشید.",
    "Anything simple, like \"family\".":
        "هر چیز ساده‌ای، مثل «family».",
    "The password that goes with the username. Without both, anyone on your network can use the proxy.":
        "رمزی که با نام کاربری می‌آید. اگر هر دو نباشند، هر کسی در شبکه‌تان می‌تواند از پروکسی استفاده کند.",
    "Pick one you'd be happy to read out to a houseguest.":
        "رمزی بگذارید که بتوانید راحت برای مهمان خانه بخوانید.",
    "Peeks at the start of a connection to learn the website's name, so name-based routing rules still work when an app connects by number.":
        "ابتدای هر اتصال را نگاه می‌کند تا اسم سایت را بفهمد، تا قانون‌های بر پایه‌ی اسم وقتی برنامه با عدد وصل می‌شود هم کار کنند.",
    "Needed for \"send this site direct\" to work with every app.":
        "برای اینکه «این سایت مستقیم برود» با همه‌ی برنامه‌ها جواب بدهد لازم است.",
    "Uses the discovered name only to choose the route, and still connects to the address the app asked for.":
        "اسم کشف‌شده را فقط برای انتخاب مسیر به کار می‌برد و باز هم به آدرسی که برنامه خواسته وصل می‌شود.",
    "Handy if a game or app breaks when its destination is rewritten.":
        "اگر بازی یا برنامه‌ای با عوض شدن مقصدش خراب می‌شود به کار می‌آید.",
    "Which browser's way of starting a secure connection to imitate, for servers that don't pick one themselves. Off leaves it as is.":
        "شروع اتصال امن را شبیه کدام مرورگر کند، برای سرورهایی که خودشان انتخاب نمی‌کنند. «خاموش» یعنی دست نمی‌زند.",
    "Blocked for looking unlike a browser? Try chrome.":
        "به‌خاطر شبیه مرورگر نبودن مسدود می‌شوید؟ chrome را امتحان کنید.",
    "Where the country and website lists used by routing come from.":
        "فهرست‌های کشور و سایتی که مسیریابی استفاده می‌کند از کجا می‌آیند.",
    "Chocolate4U (Iran) has extra lists made for Iranian sites.":
        "Chocolate4U (Iran) فهرست‌های اضافه‌ای برای سایت‌های ایرانی دارد.",
    "Downloads fresh country and website lists now.":
        "فهرست‌های تازه‌ی کشور و سایت را همین الان دانلود می‌کند.",
    "A site is routed wrongly? Update the lists, then reconnect.":
        "یک سایت اشتباه مسیریابی می‌شود؟ فهرست‌ها را به‌روز کنید و دوباره وصل شوید.",
    "Downloads fresh country and website lists now, and shows when they were last updated.":
        "فهرست‌های تازه‌ی کشور و سایت را همین الان دانلود می‌کند و نشان می‌دهد آخرین بار کی به‌روز شده‌اند.",
    "How often the lists refresh by themselves. Off means only when you press Update now.":
        "فهرست‌ها هر چند وقت یک‌بار خودشان تازه شوند. «خاموش» یعنی فقط وقتی «به‌روزرسانی اکنون» را بزنید.",
    "24 refreshes them once a day.":
        "عدد 24 یعنی روزی یک‌بار.",
    "Starts hidden in the tray instead of opening its window.":
        "به‌جای باز کردن پنجره، پنهان در سینی شروع می‌شود.",
    "Starts hidden in the menu bar instead of opening its window.":
        "به‌جای باز کردن پنجره، پنهان در نوار منو شروع می‌شود.",
    "It runs quietly until you need it.":
        "بی‌صدا کار می‌کند تا وقتی که لازمش داشته باشید.",
    "Connects to your active server as soon as sushTun starts.":
        "به محض شروع sushTun به سرور فعال شما وصل می‌شود.",
    "Turn on your computer and you're protected before the browser opens.":
        "کامپیوتر را روشن می‌کنید و پیش از باز شدن مرورگر محافظت شده‌اید.",
    "Saves your servers, subscriptions and settings to one file.":
        "سرورها، اشتراک‌ها و تنظیمات شما را در یک فایل ذخیره می‌کند.",
    "Moving to a new computer? Take this file with you.":
        "به کامپیوتر جدید می‌روید؟ این فایل را با خودتان ببرید.",
    "Loads a backup file and replaces your current servers and settings with what it holds.":
        "یک فایل پشتیبان را بارگیری می‌کند و سرورها و تنظیمات فعلی شما را با چیزی که در آن است جایگزین می‌کند.",
    "Fresh install? Restore and everything is back.":
        "نصب تازه؟ بازیابی کنید و همه‌چیز برمی‌گردد.",
    "The language of the app's menus and messages. Persian also flips the layout to right-to-left.":
        "زبان منوها و پیام‌های برنامه. فارسی چیدمان را هم راست‌به‌چپ می‌کند.",
    "Switch to فارسی and everything reads from the right.":
        "به فارسی که بروید، همه‌چیز از راست خوانده می‌شود.",
    "The method your system uses to decide how fast to send data on the link to the server. System default is the safe choice.":
        "روشی که سیستم شما برای تصمیم‌گیری درباره‌ی سرعتِ فرستادن داده روی خط اتصال به سرور استفاده می‌کند. «پیش‌فرض سیستم» انتخاب امن است.",
    "On a long, lossy link, bbr can help keep speeds up.":
        "روی یک خط طولانی و پرافت، bbr می‌تواند به حفظ سرعت کمک کند.",
    "The hotspot stops announcing its name, so devices must type it in to join.":
        "هات‌اسپات دیگر اسمش را اعلام نمی‌کند، پس دستگاه‌ها باید اسم را دستی وارد کنند.",
    "Keeps it out of the neighbours' Wi-Fi list.":
        "از فهرست وای‌فای همسایه‌ها بیرونش نگه می‌دارد.",
    "Devices on the hotspot can reach the internet but not each other.":
        "دستگاه‌های روی هات‌اسپات به اینترنت می‌رسند ولی به هم نه.",
    "Guests share your connection without seeing each other's phones.":
        "مهمان‌ها از اتصال شما استفاده می‌کنند بی‌آنکه گوشی‌های همدیگر را ببینند.",
    "Opens sushTun by itself whenever you sign in to your computer.":
        "هر بار که وارد کامپیوترتان می‌شوید، sushTun خودش باز می‌شود.",
    "Boot up and it is already waiting in the tray.":
        "کامپیوتر را روشن می‌کنید و sushTun از قبل توی سینی منتظر است.",
    "Boot up and it is already waiting in the menu bar.":
        "کامپیوتر را روشن می‌کنید و sushTun از قبل توی نوار منو منتظر است.",
    "Shares the tunnel with other devices through a Wi-Fi hotspot, so they need no setup. It starts when you connect; the name and password are in Settings.":
        "تونل را از طریق یک هات‌اسپات وای‌فای با دستگاه‌های دیگر به اشتراک می‌گذارد تا نیازی به تنظیم نداشته باشند. وقتی وصل می‌شوید شروع می‌شود؛ نام و رمزش در تنظیمات است.",
    "A friend's phone needs the tunnel? Let it join your laptop's hotspot.":
        "گوشی دوستتان به تونل نیاز دارد؟ بگذارید به هات‌اسپات لپ‌تاپتان وصل شود.",
    "Your list of servers: pick one, test how fast they are, and connect.":
        "فهرست سرورهایتان: یکی را انتخاب کنید، سرعتشان را تست کنید و وصل شوید.",
    "Twenty servers and no idea which one? Start here.":
        "بیست سرور دارید و نمی‌دانید کدام؟ از اینجا شروع کنید.",
    "Links that keep your server list up to date by themselves.":
        "لینک‌هایی که فهرست سرورهایتان را خودکار به‌روز نگه می‌دارند.",
    "Your provider adds new servers every month? A subscription fetches them for you.":
        "ارائه‌دهنده‌تان هر ماه سرور تازه می‌گذارد؟ اشتراک آن‌ها را برایتان می‌آورد.",
    "Decide which sites go through the tunnel and which go straight out.":
        "تعیین کنید کدام سایت‌ها از تونل بروند و کدام مستقیم بیرون بزنند.",
    "Keep your local bank direct and everything else tunnelled.":
        "بانک محلی‌تان را مستقیم نگه دارید و بقیه را از تونل بفرستید.",
    "Choose who looks up website addresses for you.":
        "انتخاب کنید چه کسی آدرس سایت‌ها را برایتان پیدا کند.",
    "Sites won't open but the connection is fine? A different DNS can help.":
        "سایت‌ها باز نمی‌شوند ولی اتصال سالم است؟ یک DNS دیگر می‌تواند کمک کند.",
    "The live log, handy tools and diagnostics.":
        "لاگ زنده، ابزارهای کاربردی و عیب‌یابی.",
    "Something odd? Look here before asking anyone for help.":
        "چیزی عجیب است؟ قبل از اینکه از کسی کمک بخواهید اینجا را ببینید.",
    "Opens the settings: startup, local proxy, anti-filter tricks, language and more.":
        "تنظیمات را باز می‌کند: شروع به کار، پروکسی محلی، ترفندهای ضدفیلتر، زبان و بیشتر.",
    "Want sushTun to start with your computer? It's in there.":
        "می‌خواهید sushTun همراه کامپیوترتان روشن شود؟ همان‌جاست.",
    "Pings your active server and the internet address from Settings (Ping target) and shows the replies.":
        "سرور فعال شما و آدرس اینترنتی تنظیمات (هدف پینگ) را پینگ می‌کند و جواب‌ها را نشان می‌دهد.",
    "Is it the server or your Wi-Fi? Compare the two lines.":
        "مشکل از سرور است یا وای‌فای شما؟ دو خط را با هم مقایسه کنید.",
    "Opens a few plain connections to the active server and shows the average, fastest and slowest time.":
        "چند اتصال ساده به سرور فعال باز می‌کند و میانگین، سریع‌ترین و کندترین زمان را نشان می‌دهد.",
    "Pages feel sluggish? See whether the server itself is the slow part.":
        "صفحه‌ها کند شده‌اند؟ ببینید خودِ سرور بخش کند ماجراست یا نه.",
    "Measures the tunnel's real traffic for a few seconds, so start a download first.":
        "ترافیک واقعی تونل را چند ثانیه اندازه می‌گیرد، پس اول یک دانلود شروع کنید.",
    "Start a big download, press this, and read your true speed.":
        "یک دانلود بزرگ شروع کنید، این را بزنید و سرعت واقعی‌تان را بخوانید.",
    "Compares your real network adapter with the tunnel over a few seconds. Windows only.":
        "کارت شبکه‌ی واقعی شما را با تونل در چند ثانیه مقایسه می‌کند. فقط ویندوز.",
    "Curious how much the tunnel costs you in speed? This tells you.":
        "کنجکاوید تونل چقدر از سرعتتان کم می‌کند؟ این می‌گوید.",
    "Adds servers: paste a link or a subscription address, a config, or load a QR image.":
        "سرور اضافه می‌کند: یک لینک یا آدرس اشتراک، یک پیکربندی بچسبانید یا یک عکس QR بارگیری کنید.",
    "A friend sent you a vless:// link? Paste it here and you're done.":
        "دوستتان یک لینک vless:// فرستاده؟ همین‌جا بچسبانید و کار تمام است.",
    "Checks how quickly the servers in the list answer and fills the Delay column. While it runs, this button becomes Cancel.":
        "سرعت جواب دادن سرورهای فهرست را می‌سنجد و ستون «تأخیر» را پر می‌کند. وقتی در حال اجراست، این دکمه به «لغو» تبدیل می‌شود.",
    "Back from a trip? Re-test to see which servers still work.":
        "از سفر برگشته‌اید؟ دوباره تست کنید ببینید کدام سرورها هنوز کار می‌کنند.",
    "Loads a small page through each server, like a real visit. Slower, but it shows what you will actually get.":
        "از هر سرور یک صفحه‌ی کوچک بارگیری می‌کند، مثل یک بازدید واقعی. کندتر است ولی نشان می‌دهد در عمل چه گیرتان می‌آید.",
    "A server that answers ping yet won't open pages? This catches it.":
        "سروری که به پینگ جواب می‌دهد ولی صفحه‌ای باز نمی‌کند؟ این پیدایش می‌کند.",
    "Only checks that each server's port answers, without loading anything. Quick, but it can't tell whether the server really works.":
        "فقط بررسی می‌کند پورت هر سرور جواب بدهد، بی‌آنکه چیزی بارگیری شود. سریع است ولی نمی‌تواند بگوید سرور واقعاً کار می‌کند یا نه.",
    "Hundreds of servers? Ping them first to weed out the dead ones.":
        "صدها سرور دارید؟ اول پینگشان کنید تا سرورهای مرده کنار بروند.",
    "Switches to the server with the lowest delay in your last test. Run Test first, otherwise there is nothing to compare.":
        "به سروری که در آخرین تست کمترین تأخیر را داشت می‌رود. اول «تست» را اجرا کنید، وگرنه چیزی برای مقایسه نیست.",
    "Twenty servers and no idea which one? One click picks the quickest.":
        "بیست سرور دارید و نمی‌دانید کدام؟ با یک کلیک سریع‌ترین انتخاب می‌شود.",
    "Deletes the servers whose last test failed, except the active one. You are asked first.":
        "سرورهایی را که آخرین تستشان ناموفق بود حذف می‌کند، به‌جز سرور فعال. اول از شما می‌پرسد.",
    "Imported 80 servers and half are dead? Test, then sweep them away.":
        "80 سرور وارد کردید و نصفشان مرده؟ تست کنید، بعد جارو کنید.",
    "Deletes extra copies of the same server (same protocol, address, port and ID) and keeps one. You are asked first.":
        "نسخه‌های اضافه‌ی یک سرور (با پروتکل، آدرس، پورت و شناسه‌ی یکسان) را حذف می‌کند و یکی را نگه می‌دارد. اول از شما می‌پرسد.",
    "Imported the same subscription twice? This tidies up.":
        "یک اشتراک را دوبار وارد کرده‌اید؟ این مرتبش می‌کند.",
    "Loads a small page through the selected server(s) and times it.":
        "از سرورهای انتخاب‌شده یک صفحه‌ی کوچک بارگیری می‌کند و زمانش را می‌گیرد.",
    "Select your three favourites and see which one is quickest today.":
        "سه سرور محبوبتان را انتخاب کنید و ببینید امروز کدام سریع‌تر است.",
    "Only checks that the selected server(s) answer, without loading anything.":
        "فقط بررسی می‌کند سرورهای انتخاب‌شده جواب بدهند، بی‌آنکه چیزی بارگیری شود.",
    "A quick \"is it even awake?\" check.":
        "یک بررسی سریع که «اصلاً بیدار است؟»",
    "Removes the selected server(s) from your list.":
        "سرورهای انتخاب‌شده را از فهرستتان حذف می‌کند.",
    "Get rid of the ones that never worked.":
        "آن‌هایی را که هیچ‌وقت کار نکردند دور بریزید.",
    "Makes this the server that Connect uses.":
        "این را همان سروری می‌کند که «اتصال» از آن استفاده می‌کند.",
    "Found a quick one? Set it active, then connect.":
        "یک سرور سریع پیدا کردید؟ فعالش کنید و بعد وصل شوید.",
    "Opens this server's details so you can change them.":
        "جزئیات این سرور را باز می‌کند تا تغییرشان بدهید.",
    "Fix a typo in the name, or swap in a new port.":
        "غلط املایی اسم را درست کنید یا یک پورت تازه بگذارید.",
    "Makes a copy you can tweak without touching the original.":
        "یک نسخه می‌سازد که بدون دست زدن به اصلی بشود تغییرش داد.",
    "Try a different port on a copy, and keep the working one safe.":
        "پورت دیگری را روی نسخه‌ی کپی امتحان کنید و نسخه‌ی سالم را نگه دارید.",
    "Puts this server's link on your clipboard. Anyone who has it can use the server, so share it with care.":
        "لینک این سرور را در کلیپ‌بورد می‌گذارد. هر کسی که لینک را داشته باشد می‌تواند از سرور استفاده کند، پس با احتیاط بفرستیدش.",
    "Paste it into a chat to give a friend the same server.":
        "آن را در یک چت بچسبانید تا همان سرور را به یک دوست بدهید.",
    "Shows this server's link as a QR code another phone can scan.":
        "لینک این سرور را به‌شکل یک کد QR نشان می‌دهد که گوشی دیگری می‌تواند اسکنش کند.",
    "Set up your phone by pointing its camera at the screen.":
        "دوربین گوشی را روی صفحه بگیرید و گوشی‌تان تنظیم می‌شود.",
    "Shows or hides the {column} column.":
        "ستون «{column}» را نشان می‌دهد یا پنهان می‌کند.",
    "Too cluttered? Hide what you never look at.":
        "شلوغ است؟ آنچه هیچ‌وقت نگاه نمی‌کنید پنهان کنید.",

    # -- main_window.py -------------------------------------------------
    "Restored leftover network settings from a previous session.":
        "تنظیمات شبکه باقی‌مانده از نشست قبلی بازگردانی شد.",
    "Could not restore leftover network settings: {error}":
        "بازگردانی تنظیمات شبکه باقی‌مانده ممکن نشد: {error}",
    "Could not refresh the login task: {error}": "به‌روزرسانی وظیفه ورود ممکن نشد: {error}",
    "Auto-connect skipped: no server selected.": "اتصال خودکار نادیده گرفته شد: سروری انتخاب نشده.",
    "Auto-connect: waiting for network to reach {name}…":
        "اتصال خودکار: در انتظار شبکه برای رسیدن به {name}…",
    "Auto-connect failed: {error}": "اتصال خودکار ناموفق بود: {error}",
    "no active internet interface": "هیچ رابط اینترنتی فعالی وجود ندارد",
    "Test failed: {error}": "تست ناموفق بود: {error}",
    "Connection failed: {error}": "اتصال ناموفق بود: {error}",
    "Test finished.": "تست تمام شد.",
    "Connect": "اتصال",
    "Disconnect": "قطع اتصال",
    "Restore network": "بازگردانی شبکه",
    "Low usage": "مصرف کم",
    "Share via hotspot": "اشتراک با هات‌اسپات",
    "Not available on this platform yet.": "هنوز روی این پلتفرم در دسترس نیست.",
    "Route devices on this PC's Windows hotspot through the tunnel, "
    "so phones need no setup of their own.":
        "دستگاه‌های متصل به هات‌اسپات ویندوز این رایانه را از طریق تونل عبور بده، "
        "تا گوشی‌ها نیازی به تنظیم جداگانه نداشته باشند.",
    "Start a Wi-Fi hotspot whose devices use the tunnel, so phones need "
    "no setup of their own. Its name and password appear in the log.":
        "یک هات‌اسپات Wi-Fi راه‌اندازی کن که دستگاه‌هایش از تونل استفاده کنند، تا گوشی‌ها نیازی "
        "به تنظیم جداگانه نداشته باشند. نام و رمز آن در گزارش نمایش داده می‌شود.",
    "Reconnect now": "اتصال دوباره",
    "Live log": "گزارش زنده",
    "Tools": "ابزارها",
    "Filter log…": "فیلتر گزارش…",
    "Copy": "کپی",
    "Clear": "پاک کردن",
    "Connect to see xray's output here.": "وصل شوید تا خروجی xray را همین‌جا ببینید.",
    "Shows only the log lines containing what you type.":
        "فقط خط‌هایی از گزارش را نشان می‌دهد که متن شما را داشته باشند.",
    "Type \"error\" to see only the failures.":
        "«error» را بنویسید تا فقط خطاها را ببینید.",
    "Copies the log lines you see right now.":
        "خط‌هایی از گزارش را که همین حالا می‌بینید کپی می‌کند.",
    "Paste them into a message when asking for help.":
        "وقتی کمک می‌خواهید، آن‌ها را در پیامتان بچسبانید.",
    "Empties the log view. New lines keep arriving.":
        "نمای گزارش را خالی می‌کند. خط‌های جدید همچنان می‌رسند.",
    "Clear it right before connecting to catch fresh output.":
        "درست قبل از وصل شدن پاکش کنید تا خروجی تازه را بگیرید.",
    "macOS cannot run a Wi-Fi hotspot while it is itself on Wi-Fi. To share the tunnel, "
    "turn on Settings → Local proxy → Allow other devices on your network, and set this "
    "Mac as the proxy on the other device.":
        "macOS وقتی خودش به Wi-Fi وصل است نمی‌تواند هات‌اسپات Wi-Fi بسازد. برای اشتراک تونل، "
        "تنظیمات ← پروکسی محلی ← «اجازه به دستگاه‌های دیگر در شبکه شما» را روشن کنید و این Mac را "
        "به‌عنوان پروکسی در دستگاه دیگر تنظیم کنید.",
    "Not running as administrator — connecting will fail.":
        "به‌عنوان مدیر اجرا نشده — اتصال با خطا مواجه خواهد شد.",
    "macOS privacy protection kept the administrator copy of sushTun out of this folder "
    "(Desktop, Documents and Downloads are protected). Move sushTun to Applications or "
    "another folder and open it again.":
        "حفاظت از حریم خصوصی macOS اجازه نداد نسخهٔ مدیر sushTun به این پوشه دسترسی داشته باشد "
        "(Desktop، Documents و Downloads محافظت‌شده‌اند). sushTun را به Applications یا پوشهٔ "
        "دیگری منتقل کنید و دوباره باز کنید.",
    "Show": "نمایش",
    "Quit": "خروج",
    # -- macOS-native menu bar (darwin only) -------------------------------
    "About sushTun": "درباره sushTun",
    "Settings…": "تنظیمات…",
    "Hide sushTun": "پنهان کردن sushTun",
    "Quit sushTun": "خروج از sushTun",
    "Cut": "برش",
    "Paste": "چسباندن",
    "Select All": "انتخاب همه",
    "Window": "پنجره",
    "Close Window": "بستن پنجره",
    "Help": "راهنما",
    "sushTun Help": "راهنمای sushTun",
    "Start hidden in the menu bar": "شروع پنهان در نوار منو",
    "No servers": "سروری وجود ندارد.",
    "Delete {n} server(s)?": "{n} سرور حذف شود؟",
    "Active server changed": "سرور فعال تغییر کرد",
    "Clipboard has no importable server link.": "کلیپ‌بورد شامل لینک قابل‌وارد‌کردنی نیست.",
    "Imported {n} server(s).": "{n} سرور وارد شد.",
    "Imported {n} server(s), skipped {skipped} duplicate(s).":
        "{n} سرور وارد شد، {skipped} مورد تکراری رد شد.",
    "Skipped {n} duplicate server(s) — already in the list.":
        "{n} سرور تکراری رد شد — از قبل در فهرست هست.",
    "Active server set to {name}": "سرور فعال روی {name} تنظیم شد",
    "Active server set to {name}.": "سرور فعال روی {name} تنظیم شد.",
    "Remove {n} failed server(s)?": "{n} سرور ناموفق حذف شود؟",
    "No failed servers to remove.": "سرور ناموفقی برای حذف وجود ندارد.",
    "Remove {n} duplicate server(s)?": "{n} سرور تکراری حذف شود؟",
    "No duplicate servers to remove.": "سرور تکراری‌ای برای حذف وجود ندارد.",
    "Refreshing {name}…": "در حال به‌روزرسانی {name}…",
    "Subscription refresh failed: {error}": "به‌روزرسانی اشتراک ناموفق بود: {error}",
    "No trusted CA certificates were found on this system. Install the ca-certificates package or set SSL_CERT_FILE.":
        "هیچ گواهی CA معتبری روی این سیستم پیدا نشد. بستهٔ ca-certificates رو نصب کن یا SSL_CERT_FILE رو تنظیم کن.",
    "Subscription updated.": "اشتراک به‌روزرسانی شد.",
    "Delete subscription and its profiles?": "اشتراک و سرورهای آن حذف شود؟",
    "No enabled subscriptions to update.": "اشتراک فعالی برای به‌روزرسانی وجود ندارد.",
    "Updating 0 of {n} subscriptions…": "در حال به‌روزرسانی 0 از {n} اشتراک…",
    "Update all failed: {error}": "به‌روزرسانی همه ناموفق بود: {error}",
    "Updated {n} of {total} subscriptions.": "{n} از {total} اشتراک به‌روزرسانی شد.",
    "First error: {error}": "اولین خطا: {error}",
    "sushTun {tag} is available": "نسخه {tag} از sushTun در دسترس است",
    "No profile": "بدون سرور",
    "Import or select a profile first.": "ابتدا یک سرور وارد کنید یا انتخاب کنید.",
    "Working…": "در حال انجام…",
    "RUNNING": "در حال اجرا",
    "STOPPED": "متوقف شده",
    "{items} changed": "{items} تغییر کرد",
    "Log level": "سطح لاگ",
    "Core options": "گزینه‌های هسته",
    "Geo data updated": "داده‌های جغرافیایی به‌روزرسانی شد",
    "Settings restored from backup": "تنظیمات از نسخه پشتیبان بازیابی شد",
    "Routing saved": "مسیریابی ذخیره شد",
    "DNS saved": "DNS ذخیره شد",
    "Low usage on": "مصرف کم روشن",
    "Low usage off": "مصرف کم خاموش",
    "Anti-filter on": "ضدفیلتر روشن",
    "Anti-filter off": "ضدفیلتر خاموش",
    "Routing changed": "مسیریابی تغییر کرد",
    "Geo data updated.": "داده‌های جغرافیایی به‌روزرسانی شد.",
    "Hotspot sharing off.": "اشتراک‌گذاری هات‌اسپات خاموش شد.",
    "Hotspot sharing on — it starts when you connect.":
        "اشتراک‌گذاری هات‌اسپات روشن شد — با اتصال بعدی راه می‌افتد.",
    "Starting the hotspot…": "در حال روشن کردن هات‌اسپات…",
    "Hotspot is on.": "هات‌اسپات روشن است.",
    "Hotspot could not start: {error}": "هات‌اسپات روشن نشد: {error}",
    "Still running here. Quit from this icon's menu, or press Ctrl+Q.":
        "همچنان در حال اجراست. از منوی این آیکون خارج شوید یا Ctrl+Q را بزنید.",
    "Still running in the menu bar. Quit from this icon's menu, or press Cmd+Q.":
        "همچنان در نوار منو در حال اجراست. از منوی این آیکون خارج شوید یا Cmd+Q را بزنید.",

    # -- self-healing: the tunnel that reconnects by itself -----------------
    "Reconnecting…": "در حال اتصال دوباره…",
    "Reconnecting to {name}…": "در حال اتصال دوباره به {name}…",
    "Connection lost. Reconnecting…": "اتصال قطع شد. در حال اتصال دوباره…",
    "Internet is blocked until the VPN is back.":
        "تا وصل شدن دوبارهٔ VPN اینترنت قطع است.",
    "Reconnecting… internet is blocked until the VPN is back.":
        "در حال اتصال دوباره… تا برگشتن VPN اینترنت بسته می‌ماند.",
    "Switched to {name}": "سرور عوض شد: {name}",
    "The other server is carrying the traffic now.":
        "سرور قبلی جواب نمی‌داد؛ حالا ترافیک از این سرور رد می‌شود.",
    "Your settings file was damaged. The last good copy was restored; please check Security.":
        "فایل تنظیمات خراب شده بود و آخرین نسخهٔ سالم برگردانده شد. لطفاً صفحهٔ امنیت را یک بار نگاه کن.",

    # -- dialogs.py: SettingsDialog language ---------------------------------
    "Language": "زبان",
    "Restart sushTun to apply the new language.": "برای اعمال زبان جدید، sushTun را دوباره اجرا کنید.",

    # -- standard QDialogButtonBox text, overridden explicitly -------------
    "Save": "ذخیره",
    "OK": "تأیید",

    # -- core/connection.py's on_step callback (ui/main_window.py._on_step) --
    # A small, fixed set of the (English-only, core/ stays that way) step
    # strings connection.py emits -- tr() translates these known ones and
    # falls back to English for any dynamic one (an interface name, an
    # exception message) it has never seen.
    "Experimental platform (Linux) — network backend is unverified.":
        "پلتفرم آزمایشی (Linux) — باطن شبکه تأیید نشده است.",
    "Detecting active interface...": "در حال شناسایی رابط فعال...",
    "Backing up DNS...": "در حال پشتیبان‌گیری از DNS...",
    "Building runtime config...": "در حال ساخت پیکربندی اجرایی...",
    "Starting Xray...": "در حال اجرای Xray...",
    "Serverless: the first server is dialed through the local fragmenting outbound.": "سرورلس: اولین سرور از مسیر خروجی تکه‌تکه‌کنندهٔ محلی وصل می‌شود.",
    "Serverless only: no server; sites see this network's own IP.": "فقط سرورلس: بدون سرور؛ سایت‌ها IP همین شبکه را می‌بینند.",
    "Waiting for TUN adapter...": "در انتظار آداپتور TUN...",
    "Configuring tunnel adapter...": "در حال پیکربندی آداپتور تونل...",
    "Routing DNS and traffic through the tunnel...": "در حال مسیریابی DNS و ترافیک از طریق تونل...",
    "WARNING: DNS could not be routed through the tunnel — "
    "lookups will leave unencrypted via the local network.":
        "هشدار: DNS نتوانست از طریق تونل مسیریابی شود — "
        "درخواست‌ها به‌صورت رمزنگاری‌نشده از شبکه محلی خارج می‌شوند.",
    "Connected.": "متصل شد.",
    "Starting Windows hotspot...": "در حال راه‌اندازی هات‌اسپات ویندوز...",
    "Hotspot settings applied.": "تنظیمات هات‌اسپات اعمال شد.",
    "WARNING: Windows kept its own hotspot name and password.":
        "هشدار: ویندوز نام و رمز هات‌اسپات خودش را نگه داشت.",
    "Starting Wi-Fi hotspot...": "در حال راه‌اندازی هات‌اسپات Wi-Fi...",
    "Gateway mode on — hotspot clients now use the tunnel.":
        "حالت دروازه روشن است — کلاینت‌های هات‌اسپات اکنون از تونل استفاده می‌کنند.",
    "Building runtime config (macOS: SOCKS + tun2socks bridge)...":
        "در حال ساخت پیکربندی اجرایی (macOS: پل SOCKS + tun2socks)...",
    "Starting tun2socks bridge...": "در حال اجرای پل tun2socks...",
    "Previous session left DNS pointing at 127.0.0.1. Restoring...":
        "نشست قبلی DNS را روی 127.0.0.1 رها کرده بود. در حال بازگردانی...",
    # core/connection.py: the IPv6-server refusal, raised as a ConnectError and
    # shown by ui/main_window.py._on_conn_done's tr(error).
    "This server only has an IPv6 address, which does not work together with "
    "the kill switch. Turn the kill switch off or use another server.":
        "این سرور فقط نشانی IPv6 دارد و با کیل‌سوئیچ کار نمی‌کند. "
        "کیل‌سوئیچ را خاموش کن یا سرور دیگری بردار.",
    "Disconnecting...": "در حال قطع اتصال...",
    "Network restored.": "شبکه بازگردانی شد.",
    "Tunnel DNS was cleared by another program — restored.":
        "DNS تونل توسط برنامه دیگری پاک شده بود — بازگردانی شد.",
    "WARNING: tunnel DNS was cleared by another program and could not "
    "be restored — lookups are leaving outside the tunnel.":
        "هشدار: DNS تونل توسط برنامه دیگری پاک شد و بازگردانی نشد — "
        "درخواست‌ها بیرون از تونل خارج می‌شوند.",

    # -- missed on the first pass, caught by test_i18n_coverage.py ----------
    "XUDP concurrency": "هم‌روندی XUDP",
    "Allow other devices on your network": "اجازه به دستگاه‌های دیگر در شبکه شما",
    "Routing": "مسیریابی",
    "{what} — reconnect to apply.": "{what} — برای اعمال، دوباره متصل شوید.",
    # -- ui/update_dialog + General: in-app update --------------------------
    "Update sushTun": "به‌روزرسانی sushTun",
    "Download and install": "دانلود و نصب",
    "You have version {version}.": "نسخه‌ی فعلی شما {version} است.",
    "No release notes.": "توضیحاتی برای این نسخه ثبت نشده است.",
    "What's new": "تازه‌ها",
    "Download progress": "پیشرفت دانلود",
    "Later": "بعداً",
    "Open the download page": "باز کردن صفحه‌ی دانلود",
    "This copy can't update itself. Download {version} and replace "
    "it by hand.":
        "این نسخه نمی‌تواند خودش را به‌روزرسانی کند. {version} را دانلود کنید "
        "و دستی جایگزین کنید.",
    "Couldn't open a browser. The page is {url}":
        "مرورگر باز نشد. نشانی صفحه: {url}",
    "You opened sushTun {this}, but another copy is already running — the "
    "window on screen is that one. Quit it first, then open this copy again.":
        "شما sushTun {this} را باز کردید، ولی نسخه‌ی دیگری از قبل در حال اجراست — "
        "پنجره‌ای که می‌بینید مال آن است. اول آن را ببندید، بعد این نسخه را باز کنید.",
    "You opened sushTun {this}, but sushTun {running} is already running — the "
    "window on screen is that one. Quit it first, then open this copy again.":
        "شما sushTun {this} را باز کردید، ولی sushTun {running} از قبل در حال اجراست — "
        "پنجره‌ای که می‌بینید مال آن است. اول آن را ببندید، بعد این نسخه را باز کنید.",
    "Stopping…": "در حال توقف…",
    "Downloading {name}…": "در حال دانلود {name}…",
    "Downloaded {done} of {total}": "{done} از {total} دانلود شد",
    "Downloaded {done}": "{done} دانلود شد",
    "Update cancelled.": "به‌روزرسانی لغو شد.",
    "Update failed: {error}": "به‌روزرسانی ناموفق بود: {error}",
    "unknown error": "خطای ناشناخته",
    "Try again": "تلاش دوباره",
    "Downloaded and checked. sushTun will close to finish.":
        "دانلود و بررسی شد. sushTun برای تکمیل بسته می‌شود.",
    "Restart and install": "راه‌اندازی دوباره و نصب",
    "Installing…": "در حال نصب…",
    "Check now": "بررسی کن",
    "Checking…": "در حال بررسی…",
    "Could not reach GitHub.": "دسترسی به GitHub ممکن نشد.",
    "You're up to date.": "شما به‌روز هستید.",
    "Version {version}": "نسخه {version}",

    # -- first-run tour -----------------------------------------------------
    "Put servers in a row so your traffic hops through each one.":
        "چند سرور را پشت سر هم بگذارید تا ترافیکتان از هرکدام یکی‌یکی عبور کند.",
    "A relay inside the country, then a server abroad.":
        "اول یک رله داخل کشور، بعد یک سرور در خارج.",
    "Skip": "رد کردن",
    "Back": "قبلی",
    "Next": "بعدی",
    "Welcome to sushTun": "به sushTun خوش آمدید",
    "sushTun sends your computer's internet through a server you choose, so blocked sites open and your traffic stays private. Let's take a quick look around.":
        "sushTun اینترنت کامپیوترتان را از سروری که خودتان انتخاب می‌کنید رد می‌کند؛ پس سایت‌های بسته باز می‌شوند و ترافیکتان خصوصی می‌ماند. بیایید یک نگاه سریع بیندازیم.",
    "Add your servers": "سرورهایتان را اضافه کنید",
    "Copy a server link or your provider's subscription URL, then press Import. Ctrl+V works too. A link looks like vless://…":
        "لینک یک سرور یا آدرس اشتراکی را که ارائه‌دهنده‌تان داده کپی کنید و «وارد کردن» را بزنید. Ctrl+V هم جواب می‌دهد. لینک‌ها شبیه vless://… هستند.",
    "Copy a server link or your provider's subscription URL, then press Import. Cmd+V works too. A link looks like vless://…":
        "لینک یک سرور یا آدرس اشتراکی را که ارائه‌دهنده‌تان داده کپی کنید و «وارد کردن» را بزنید. Cmd+V هم جواب می‌دهد. لینک‌ها شبیه vless://… هستند.",
    "Your server list": "فهرست سرورها",
    "Press Test to see each server's ping and the flag of the country it really exits from. Then pick the one you like.":
        "«تست» را بزنید تا پینگ هر سرور و پرچم کشوری را که واقعاً از آن بیرون می‌روید ببینید. بعد هرکدام را که خواستید انتخاب کنید.",
    "One click puts every app on your computer on the tunnel.":
        "با یک کلیک، همه‌ی برنامه‌های کامپیوترتان از تونل رد می‌شوند.",
    "Routing mode": "حالت مسیریابی",
    "Choose what goes through the tunnel. For example: Iranian sites open directly, everything else goes through the tunnel.":
        "تعیین کنید چه چیزهایی از تونل رد شوند. مثلاً سایت‌های ایرانی مستقیم باز شوند و بقیه از تونل بروند.",
    "A server connects but nothing loads? Switch this on, then reconnect.":
        "سرور وصل می‌شود ولی چیزی باز نمی‌شود؟ این را روشن کنید و دوباره وصل شوید.",
    "Put servers in a row so your traffic hops through each one. Test tells you where you exit and which link breaks.":
        "چند سرور را پشت سر هم بگذارید تا ترافیکتان از هرکدام یکی‌یکی عبور کند. با «تست» می‌فهمید از کجا بیرون می‌روید و کدام حلقه مشکل دارد.",
    "Share the tunnel with your phone: turn this on and join your computer's Wi-Fi hotspot.":
        "تونل را با گوشی‌تان شریک شوید: این را روشن کنید و گوشی را به هات‌اسپات وای‌فای کامپیوترتان وصل کنید.",
    "You're all set": "همه‌چیز آماده است",
    "Finish tour": "تمام",
    "Hover anything: every control explains itself. You can replay this tour from Settings → General.":
        "ماوس را روی هر چیزی نگه دارید، خودش توضیح می‌دهد. این راهنما را هر وقت خواستید از تنظیمات ← عمومی دوباره ببینید.",
    "Welcome tour": "راهنمای شروع",
    "Show the tour again": "نمایش دوباره‌ی راهنما",
    "Starts when you close Settings": "با بستن تنظیمات شروع می‌شود",
    "Replays the short walk through the app that you saw on first launch. It starts when you close Settings.":
        "همان گشت کوتاهی را که بار اول دیدید دوباره نشان می‌دهد. با بستن تنظیمات شروع می‌شود.",
    "Showing sushTun to a friend? Replay it for them.":
        "می‌خواهید sushTun را به دوستتان نشان بدهید؟ راهنما را برایش دوباره پخش کنید.",

    # -- ui/a-foundation: connection header ----------------------------------
    "Connected": "متصل",
    "Disconnected": "قطع شده",
    "sushTun — Disconnected": "sushTun — قطع شده",
    "sushTun — Connecting…": "sushTun — در حال اتصال…",
    "sushTun — Connected": "sushTun — وصل شده",
    "sushTun — Connected · {server}": "sushTun — وصل به {server}",
    "sushTun — Connected · {country}": "sushTun — وصل · {country}",
    "sushTun — Connected · {server} ({country})": "sushTun — وصل به {server} ({country})",
    "Down / Up": "دانلود / آپلود",
    "This session": "این نشست",
    "More connection actions": "گزینه‌های بیشتر اتصال",

    # -- ui/a-pages: embeddable routing/dns pages ----------------------------
    "Apply": "اعمال",
    "Revert": "بازگردانی",
    "Move rule up": "انتقال قانون به بالا",
    "Move rule down": "انتقال قانون به پایین",
    "New set": "مجموعه جدید",
    "Apply changes?": "اعمال تغییرات؟",
    "Discard": "نادیده‌گرفتن",
    "You have unsaved changes.": "تغییرات ذخیره‌نشده دارید.",

    # -- ui/a-foundation: reconnect-notice wording ------------------------
    # Technical acronyms that stay Latin inside the Persian sentence, so
    # the coverage test sees them mapped.
    "MTU": "MTU",

    # -- ui/a-shell: sidebar window ----------------------------------------
    "Filter…": "فیلتر…",
    "DNS": "DNS",
    "Activity": "فعالیت",
    "Hotspot": "هات‌اسپات",
    "SSID: {ssid} · Password: {pwd}":
        "SSID: {ssid} · رمز عبور: {pwd}",
    "Connected · {server}": "متصل · {server}",
    "off": "خاموش",
    # -- ui/a-pages-main -----------------------------------------------------
    "More server actions": "گزینه‌های بیشتر سرور",
    "Import…": "وارد کردن…",
    "Delete subscription": "حذف اشتراک",

    # -- ui/a-dialogs --------------------------------------------------------
    "Refresh": "بازخوانی",
    "0 uses the app-wide refresh interval.":
        "۰ یعنی از بازه به‌روزرسانی کلی برنامه استفاده شود.",
    "Regex. Only servers whose name matches are kept.":
        "عبارت باقاعده (regex). فقط سرورهایی که نامشان جور باشد نگه داشته می‌شوند.",

    # -- ui/a-settings: System Settings style settings window ----------------
    # New footnote for "Split the TLS handshake" Switch
    "Try this if servers connect but sites won't load.": "اگر سرورها متصل می‌شوند اما سایت‌ها باز نمی‌شوند این را امتحان کنید.",
    # Divider footnote under TLS fragment fields
    "Applies to TLS and Reality servers over TCP. The speed test uses it too, so servers that only work with it don't show as failed.":
        "برای سرورهای TLS و Reality برروی TCP اعمال می‌شود. تست سرعت هم از آن استفاده می‌کند، بنابراین سرورهایی که فقط با این کار می‌کنند به‌عنوان ناموفق نشان داده نمی‌شوند.",
    # Parameterized validation messages (different from dialogs.py which uses QMessageBox)
    "Validation failed: {err}": "بررسی ناموفق بود: {err}",
    "Settings invalid: {err}": "تنظیمات نامعتبر است: {err}",
    "Startup setting failed: {err}": "تنظیم راه‌اندازی ناموفق بود: {err}",
    # Sidebar labels and titles new to the settings window
    "General": "عمومی",
    "Split the TLS handshake": "تقسیم دست‌دهی TLS",
    "XUDP UDP443": "XUDP UDP443",
    "Backup": "پشتیبان‌گیری",
    "Done": "انجام",

    # -- ui/a-dialogs: empty server list -------------------------------------
    "No servers yet. Import a link, or add a subscription.":
        "هنوز سروری نیست. یک لینک وارد کنید یا یک اشتراک اضافه کنید.",
    "No servers match the filter.": "هیچ سروری با این فیلتر پیدا نشد.",

    # -- ui/a-shell: TCP tuning ---------------------------------------------
    "TCP Fast Open": "TCP Fast Open",
    "Saves a round trip when opening connections.":
        "باز کردن اتصال‌ها را یک رفت‌وبرگشت سریع‌تر می‌کند.",
    "Multipath TCP": "Multipath TCP",
    "Falls back to normal TCP if the system can't use it.":
        "اگر سیستم پشتیبانی نکند، از TCP معمولی استفاده می‌شود.",
    "Congestion control": "کنترل ازدحام",
    "System default": "پیش‌فرض سیستم",

    # -- ui/a-shell: UDP noise ----------------------------------------------
    "UDP noise": "نویز UDP",
    "Sends a few random packets before connecting. Hysteria2 servers only.":
        "پیش از اتصال چند بسته‌ی تصادفی می‌فرستد. فقط برای سرورهای Hysteria2.",
    "Packet size": "اندازه‌ی بسته",
    "Delay (ms)": "تأخیر (ms)",

    # -- ui/a-shell: hotspot settings page ----------------------------------
    "Network name": "نام شبکه",
    "New": "جدید",
    "WPA2": "WPA2",
    "WPA3 (if your Wi-Fi card supports it)": "WPA3 (اگر کارت Wi-Fi پشتیبانی کند)",
    "Automatic": "خودکار",
    "2.4 GHz": "2.4 GHz",
    "5 GHz": "5 GHz",
    "Band": "باند",
    "While this computer is on Wi-Fi, the hotspot uses the same band.":
        "وقتی این کامپیوتر به Wi-Fi وصل است، هات‌اسپات از همان باند استفاده می‌کند.",
    "Hide the network name": "پنهان کردن نام شبکه",
    "Keep devices apart": "جدا نگه داشتن دستگاه‌ها",
    "Devices on the hotspot can't reach each other.":
        "دستگاه‌های روی هات‌اسپات به هم دسترسی ندارند.",
    "The network name must be 1 to 32 bytes long.": "نام شبکه باید ۱ تا ۳۲ بایت باشد.",
    "The hotspot password must be 8 to 63 plain characters (A-Z, 0-9, symbols).":
        "رمز هات‌اسپات باید ۸ تا ۶۳ نویسه‌ی ساده باشد (A-Z، 0-9، نمادها).",
    "Changes apply the next time the hotspot starts.":
        "تغییرات از دفعه‌ی بعد که هات‌اسپات روشن شود اعمال می‌شوند.",
    "Keep the name Windows already uses": "همان نامی که ویندوز دارد بماند",
    "Keep the password Windows already uses": "همان رمزی که ویندوز دارد بماند",
    "Windows applies these the next time the hotspot starts, "
    "to its Mobile hotspot as a whole.":
        "ویندوز این‌ها را از دفعه‌ی بعد که هات‌اسپات روشن شود، روی کل "
        "Mobile hotspot خودش اعمال می‌کند.",
    "Sharing the tunnel over a hotspot isn't available on this system.":
        "اشتراک تونل از طریق هات‌اسپات روی این سیستم در دسترس نیست.",

    # -- ui/a-dialogs: REALITY post-quantum verify --------------------------
    "Reality ML-DSA-65 verify": "تأیید ML-DSA-65 در Reality",
    "Invalid ML-DSA-65 key": "کلید ML-DSA-65 نامعتبر است",
    "The ML-DSA-65 verify key must be the server's public key: unpadded base64url, "
    "2603 characters.":
        "کلید تأیید ML-DSA-65 باید کلید عمومی سرور باشد: base64url بدون padding، "
        "۲۶۰۳ کاراکتر.",

    # -- ui/a-dialogs: multi-exit port ---------------------------------------
    "Multi-exit port": "پورت چند خروجی",
    "One local SOCKS port where the username picks the server.":
        "یک پورت SOCKS محلی که نام کاربری، سرور خروجی را انتخاب می‌کند.",
    "Add exit": "افزودن خروجی",
    "Use socks5://USERNAME:PASSWORD@127.0.0.1:PORT. TCP only.":
        "استفاده: socks5://USERNAME:PASSWORD@127.0.0.1:PORT. فقط TCP.",
    "Some exits use a host name. With remote DNS through the tunnel, they can only be "
    "reached while the main server is up.":
        "برخی خروجی‌ها نام دامنه دارند. وقتی DNS از داخل تونل است، فقط زمانی در "
        "دسترس‌اند که سرور اصلی وصل باشد.",
    "username": "نام کاربری",
    "Remove exit": "حذف خروجی",
    "Multi-exit port: {why}": "پورت چند خروجی: {why}",
    "(missing server)": "(سرور حذف شده)",

    # -- ui/a-dialogs: port forwarding page ---------------------------------
    "Port forwarding": "انتقال پورت",
    "Each local port always reaches one fixed address, through the tunnel or directly.":
        "هر پورت محلی همیشه به یک نشانی ثابت می‌رسد، از داخل تونل یا مستقیم.",
    "Add forward": "افزودن انتقال",
    "Newer Xray servers refuse private addresses such as the server's own 127.0.0.1, "
    "so a forward to them will not connect. A shared forward can be used by anyone on "
    "your network.":
        "سرورهای جدیدتر Xray نشانی‌های خصوصی مانند 127.0.0.1 خود سرور را نمی‌پذیرند، "
        "پس انتقال به آن‌ها وصل نمی‌شود. از یک انتقال اشتراکی هر کسی در شبکه‌ی شما "
        "می‌تواند استفاده کند.",
    "host:port": "host:port",
    "Remove forward": "حذف انتقال",
    "Use this forward": "استفاده از این انتقال",
    "LAN": "LAN",
    "Let other devices on your network use this forward.":
        "بگذار دستگاه‌های دیگر شبکه هم از این انتقال استفاده کنند.",
    "Port forwarding: {why}": "انتقال پورت: {why}",
    "Through the tunnel": "از داخل تونل",
    # -- core/chains: validation ---------------------------------------------
    "Hop {hop}: two WebSocket (ws) hops in a row can lose responses when a connection closes. Put another transport between them.": "گام {hop}: دو گام WebSocket (ws) پشت‌سرهم ممکن است هنگام بسته شدن اتصال پاسخ را از دست بدهند. بین آن‌ها یک ترنسپورت دیگر بگذارید.",
    "The chain has an invalid ID.": "شناسهٔ زنجیره نامعتبر است.",
    "Chain hops must be a list of profile IDs.": "گام‌های زنجیره باید فهرستی از شناسه‌های پروفایل باشند.",
    "A chain must contain between 2 and 8 hops.": "زنجیره باید بین 2 تا 8 گام داشته باشد.",
    "Hop {hop}: HTTP and SOCKS servers only work over TCP.":
        "گام {hop}: سرورهای HTTP و SOCKS فقط از طریق TCP کار می‌کنند.",
    "Hop {hop} has an invalid profile ID.": "شناسهٔ پروفایل گام {hop} نامعتبر است.",
    "Profile {name} is used twice in the chain.": "پروفایل {name} دو بار در زنجیره استفاده شده است.",
    "The server for hop {hop} no longer exists.": "سرور گام {hop} دیگر وجود ندارد.",
    "Hop {hop}: protocol {protocol} is not verified for chains.": "گام {hop}: پروتکل {protocol} برای زنجیره‌ها تأیید نشده است.",
    "Hop {hop} is missing an address or credential settings.": "گام {hop} فاقد آدرس یا تنظیمات احراز هویت است.",
    "Hop {hop}: transport {transport} is not verified for chains.": "گام {hop}: انتقال {transport} برای زنجیره‌ها تأیید نشده است.",
    "Hop {hop}: XHTTP separate download settings bypass earlier hops and cannot be chained.": "گام {hop}: تنظیمات دانلود جداگانهٔ XHTTP گام‌های قبلی را دور می‌زند و امکان قرارگیری در زنجیره را ندارد.",
    "Hop {hop}: flow {flow} is not verified for chains.": "گام {hop}: جریان {flow} برای زنجیره‌ها تأیید نشده است.",
    "Mux and XUDP are not verified for chains; disable mux to connect.": "Mux و XUDP برای زنجیره‌ها تأیید نشده‌اند؛ برای اتصال mux را غیرفعال کنید.",
    "Serverless works only with TCP servers; {name} uses {protocol}.": "سرورلس فقط با سرورهای TCP کار می‌کند؛ {name} از {protocol} استفاده می‌کند.",
    "Serverless needs a TLS or REALITY server; {name} has no TLS.": "سرورلس به سروری با TLS یا REALITY نیاز دارد؛ {name} TLS ندارد.",
    "Serverless cannot cover {name}: its XHTTP download settings dial separately.": "سرورلس نمی‌تواند {name} را پوشش دهد: تنظیمات دانلود XHTTP آن جدا و مستقیم وصل می‌شود.",
    "The template already uses chain outbound tag {tag}.": "قالب از قبل از برچسب خروجی زنجیرهٔ {tag} استفاده می‌کند.",
    "The template has no proxy outbound for the chain.": "قالب فاقد خروجی proxy برای زنجیره است.",

    # -- Chains: card details -----------------------------------------------
    # The tile units stay short on purpose: at the minimum window width the
    # metric tiles are ~110px, and the full "مگابیت/ثانیه" pushed value+unit
    # onto two lines. The tile caption already says Download/دریافت.
    'ms': 'میلی‌ثانیه',
    'Mbit/s': 'مگابیت',
    'Tested just now': 'همین الان آزمایش شد',
    'Tested {n} min ago': '{n} دقیقه پیش',
    'Tested {n} hours ago': '{n} ساعت پیش',
    'Tested {n} days ago': '{n} روز پیش',
    '{n} ms': '{n} میلی\u200cثانیه',
    'Entry': 'ورودی',
    'Exit': 'خروجی',
    'Hop': 'گام',
    'Server': 'سرور',
    'Transport / security': 'انتقال / امنیت',
    'Outbound tag': 'برچسب خروجی',
    'Dials through': 'اتصال از طریق',
    "Only the entry is bound to the network card; Xray's dialerProxy dials every later hop through the previous one, never directly through the local network.": 'فقط ورودی به کارت شبکه متصل است؛ dialerProxy در Xray هر گام بعدی را از طریق گام قبلی وصل می\u200cکند و هرگز مستقیماً به شبکهٔ محلی وصل نمی\u200cشود.',
    'Not tested': 'آزمایش نشده',
    'Verified': 'تأیید شده',
    'Skips hops': 'پرش از گام\u200cها',
    'Broken': 'قطع شده',
    'Testing…': 'در حال آزمایش…',
    'Testing link {n} of {total}…': 'آزمایش پیوند {n} از {total}…',
    'A route with a little more reach': 'مسیری برای دسترسی بیشتر',
    'Connect through a relay inside the country, then a server abroad. Test the path to check where your traffic exits.': 'ابتدا به یک واسط داخل کشور و سپس به سروری در خارج وصل شوید. مسیر را آزمایش کنید تا محل خروج ترافیک مشخص شود.',
    '{name} (copy)': '{name} (کپی)',

    # -- Chains: help tooltips ----------------------------------------------
    'Follow the arrows from you to the Internet; each link shows the delay it adds.': 'پیکان\u200cها را از شما تا اینترنت دنبال کنید؛ روی هر پیوند تأخیری که اضافه می\u200cکند دیده می\u200cشود.',
    '42 ms above a link means that hop adds 42 ms.': '۴۲ میلی\u200cثانیه بالای یک پیوند یعنی آن گام ۴۲ میلی\u200cثانیه تأخیر اضافه می\u200cکند.',
    'Manage this chain: edit, duplicate or delete it.': 'مدیریت این زنجیره: ویرایش، کپی یا حذف.',
    'Duplicate a chain to try another exit.': 'برای امتحان خروجی دیگر از زنجیره کپی بگیرید.',
    'Change the servers in this chain or their order.': 'سرورهای این زنجیره یا ترتیب آن\u200cها را تغییر دهید.',
    'Swap the last server to try a different exit.': 'سرور آخر را عوض کنید تا خروجی دیگری امتحان شود.',
    'Make a copy of this chain and keep the original.': 'از این زنجیره کپی بگیرید و نسخهٔ اصلی را نگه دارید.',
    'Copy it, then change only the exit server.': 'کپی بگیرید و فقط سرور خروجی را عوض کنید.',
    'Remove this saved chain; your servers stay in your list.': 'این زنجیرهٔ ذخیره\u200cشده را حذف کنید؛ سرورهایتان در فهرست می\u200cمانند.',
    'Delete a chain you no longer use.': 'زنجیره\u200cای را که دیگر لازم ندارید حذف کنید.',
    'See which outbound carries each hop.': 'ببینید هر گام از کدام خروجی عبور می\u200cکند.',
    'chain-1 carries the second server.': 'chain-1 ترافیک سرور دوم را حمل می\u200cکند.',
    'Check every link and the country websites see as your exit.': 'همهٔ پیوندها و کشوری را که سایت\u200cها به\u200cعنوان خروجی شما می\u200cبینند بررسی کنید.',
    'Run it before a video call.': 'پیش از یک تماس تصویری اجرایش کنید.',
    'Stop sending your traffic through this chain.': 'دیگر ترافیک را از این زنجیره نفرستید.',
    'Disconnect to go back to your normal connection.': 'قطع کنید تا به اتصال معمولی برگردید.',
    'Send all your traffic through this chain.': 'همهٔ ترافیک را از این زنجیره عبور دهید.',
    'Connect before opening sites that need the exit country.': 'پیش از باز کردن سایت\u200cهایی که به کشور خروجی نیاز دارند وصل شوید.',
    'One row per hop: its server, its outbound tag and what it dials through.': 'هر ردیف یک گام است: سرور، برچسب خروجی و مسیری که از آن وصل می\u200cشود.',
    'Stop the test that is running.': 'آزمایشی را که در حال اجراست متوقف کنید.',
    'Cancel it if you need the bandwidth for a call.': 'اگر پهنای باند را برای تماس لازم دارید لغو کنید.',
    'Build a path of two to eight servers.': 'مسیری از دو تا هشت سرور بسازید.',
    'A name for this chain so you can spot it in the list.': 'نامی برای این زنجیره تا در فهرست پیدایش کنید.',
    'Evening detour.': 'گردش عصرانه.',
    'Servers you can add to the path; double-click one to add it.': 'سرورهایی که می\u200cتوانید به مسیر اضافه کنید؛ روی هرکدام دوبار کلیک کنید تا اضافه شود.',
    'Start with your relay inside the country.': 'از واسط داخل کشور شروع کنید.',
    'Add the selected server to the end of the path.': 'سرور انتخاب\u200cشده را به انتهای مسیر اضافه کنید.',
    'Select a server in Available servers and press Add.': 'سروری را در سرورهای موجود انتخاب کنید و «افزودن» را بزنید.',
    'Remove the selected hop from the path.': 'گام انتخاب\u200cشده را از مسیر حذف کنید.',
    'Drop a hop that slows things down.': 'گامی را که سرعت را کم می\u200cکند بردارید.',
    'Move the selected hop one place toward you.': 'گام انتخاب\u200cشده را یک جا به سمت خودتان ببرید.',
    'Put your relay inside the country first.': 'واسط داخل کشور را اول بگذارید.',
    'Move the selected hop one place toward the Internet.': 'گام انتخاب\u200cشده را یک جا به سمت اینترنت ببرید.',
    'Put the foreign server last: it is your exit.': 'سرور خارجی را آخر بگذارید؛ همان خروجی شماست.',
    'Close without saving; the saved chain stays as it was.': 'بدون ذخیره ببندید؛ زنجیرهٔ ذخیره\u200cشده همان\u200cطور می\u200cماند.',
    'Changed your mind? Cancel.': 'نظرتان عوض شد؟ انصراف بدهید.',
    'Save this chain to your list.': 'این زنجیره را در فهرست خود ذخیره کنید.',
    'Save it, then press Test on its card.': 'ذخیره کنید و روی کارتش «تست» را بزنید.',
    'Remove this hop from the path.': 'این گام را از مسیر حذف کنید.',
    'Drop the middle hop to shorten the path.': 'گام وسط را بردارید تا مسیر کوتاه\u200cتر شود.',
    'The route in order: the first hop first, the last hop is your Internet exit.': 'مسیر به ترتیب: گام اول در ابتدا و گام آخر خروجی اینترنت شماست.',
    'Drag a server up or down to reorder it.': 'سروری را بالا یا پایین بکشید تا ترتیبش عوض شود.',

    # -- Chains: paths and verification -------------------------------------
    'Available servers': 'سرورهای موجود',
    'Cancel test': 'لغو آزمایش',
    'Chains': 'زنجیره\u200cها',
    'Choose the route. Verify the exit.': 'مسیر را انتخاب کنید. خروجی را تأیید کنید.',
    'Connect this saved route; your relay has company.': 'به این مسیر ذخیره\u200cشده متصل شوید؛ واسط شما همسفر دارد.',
    'Delete this saved chain?': 'این زنجیرهٔ ذخیره\u200cشده حذف شود؟',
    'Download': 'دریافت',
    'Edit chain': 'ویرایش زنجیره',
    'Exit unverified — test again to confirm the last server': 'خروجی تأیید نشده — برای تأیید سرور آخر دوباره آزمایش کنید',
    'How it is wired': 'اتصال\u200cها چگونه کار می\u200cکنند',
    'Internet': 'اینترنت',
    'Missing server': 'سرور حذف\u200cشده',
    'Move down': 'انتقال به پایین',
    'Move up': 'انتقال به بالا',
    'New chain': 'زنجیرهٔ جدید',
    'Not tested yet': 'هنوز آزمایش نشده',
    'Ordered path': 'ترتیب مسیر',
    'Remove': 'حذف',
    'Round trip': 'رفت\u200cوبرگشت',
    'Test cancelled': 'آزمایش لغو شد',
    'This server appears twice.': 'این سرور دو بار آمده است.',
    'You': 'شما',
    'breaks here': 'قطع در اینجا',
    'network card': 'کارت شبکه',
    'none': 'بدون',


    # -- ui/a-shell: Windows hotspot read ------------------------------------
    "Keep Windows setting": "حفظ تنظیم ویندوز",
    "Couldn't read Windows' hotspot settings. Empty fields keep what Windows already uses.":
        "تنظیمات هات‌اسپات ویندوز خوانده نشد. فیلدهای خالی همان مقدار ویندوز را نگه می‌دارند.",
    "Serverless": "سرورلس",
    "Sends the first server's connection out through Serverless: the TLS handshake leaves your device in small pieces, so filtering that reads the server name misses it. Works with TLS and REALITY servers, alone or as the first link of a chain.":
        "اتصال اولین سرور را از مسیر سرورلس می‌فرستد: دست‌دادن TLS تکه‌تکه از دستگاهت بیرون می‌رود، برای همین فیلترینگی که اسم سرور را از آن می‌خواند نمی‌بیندش. با سرورهای TLS و REALITY کار می‌کند، چه تنها و چه به‌عنوان اولین حلقهٔ زنجیره.",
    "Your CDN server keeps getting reset by the filter? Turn this on and connect again.":
        "سرور CDNت مدام توسط فیلتر ریست می‌شود؟ این را روشن کن و دوباره وصل شو.",
    "Serverless turned on": "سرورلس روشن شد",
    "Serverless turned off": "سرورلس خاموش شد",
    "Connect with Serverless only": "اتصال فقط با سرورلس",
    "Connects with no server: sites are reached straight from your network, with the filter's name and DNS checks dodged. Your IP stays Iranian.": "بدون هیچ سروری وصل می‌شود: سایت‌ها مستقیم از اینترنت خودت باز می‌شوند و از بررسی اسم و DNS فیلترینگ رد می‌شوند. IP تو ایرانی می‌ماند.",
    "Connect without a server?": "اتصال بدون سرور؟",
    "Serverless only connects with no server behind it. Your IP stays Iranian, so:\n\n• services that block Iran (some AI tools, Google Play, …) still won't open;\n• sites whose IP addresses are blocked outright still won't open.\n\nIt only gets past name and DNS filtering. For the rest, connect to a server, and turn the Serverless button on if the server itself gets filtered.": "«فقط سرورلس» بدون هیچ سروری وصل می‌شود. IP تو ایرانی می‌ماند، پس:\n\n• سرویس‌هایی که ایران را تحریم کرده‌اند (مثل بعضی ابزارهای هوش مصنوعی و گوگل‌پلی) باز نمی‌شوند؛\n• سایت‌هایی که IPشان کامل بسته شده باز نمی‌شوند.\n\nفقط از فیلترینگ اسم سایت و DNS رد می‌شود. برای بقیه به یک سرور وصل شو، و اگر خود سرور فیلتر می‌شود دکمهٔ سرورلس را هم روشن کن.",
    "Don't show this again": "دیگر نشان نده",
    "Serverless only": "فقط سرورلس",

    # -- F2: security notifications + education + macOS helper offer --------
    "Protect your real IP": "حفظ IP واقعی‌ات",
    "sushTun can stop your real IP from leaking to AI sites. Recommended for AI accounts: the kill switch, strict mode and the leak check, in Settings → Security. The OS firewall is the strongest layer, but it can cut your internet if something goes wrong. Nothing is protected before you connect or after you disconnect, and Serverless-only always uses your real IP.":
        "sushTun می‌تواند جلوی نشت IP واقعی‌ات به سایت‌های هوش مصنوعی را بگیرد. برای حساب‌های هوش مصنوعی پیشنهاد می‌شود: کیل‌سوئیچ، حالت سخت‌گیرانه و بررسی نشت، در تنظیمات ← امنیت. فایروالِ سیستم قوی‌ترین لایه است، ولی اگر چیزی خراب شود ممکن است اینترنتت را قطع کند. قبل از وصل شدن و بعد از قطع شدن هیچ‌چیز محافظت نمی‌شود، و حالت «فقط سرورلس» همیشه از IP واقعی‌ات استفاده می‌کند.",
    "Skip the password next time?": "بار بعدی گذرواژه را رد کنی؟",
    "Update the password-free helper?": "کمکیِ بدون‌گذرواژه رو به‌روز کنم؟",
    "The helper is from another version of sushTun, so it asked for your password again. Updating it takes one password.":
        "این کمکی مال یه نسخه‌ی دیگه‌ی sushTunه، واسه همین دوباره گذرواژه خواست. به‌روز کردنش فقط یه بار گذرواژه می‌خواد.",
    "Install a small background helper (one password) so sushTun opens without asking again. You can remove it any time.":
        "یک کمکی کوچک در پس‌زمینه نصب کن (یک‌بار گذرواژه) تا sushTun دیگر بدون پرسیدن باز شود. هر وقت خواستی می‌توانی حذفش کنی.",
    "Yes": "بله",
    "No": "نه",
    "Could not install the password-free helper.": "کمک‌کنندهٔ بدون گذرواژه نصب نشد.",
    "Password-free start is on: sushTun will open without asking for the password.":
        "شروع بدون گذرواژه روشن شد: sushTun دیگر بدون پرسیدن گذرواژه باز می‌شود.",
    "sushTun": "sushTun",
    # Security alert templates (core/alerts.py + core/leakcheck.py), passed to
    # tr() via Alert.template, so the coverage test derives them as dynamic.
    "VPN dropped: the tunnel is down but the app still shows connected.":
        "تونل VPN قطع شد: تونل از کار افتاده اما برنامه هنوز «وصل» نشان می‌دهد.",
    "The tunnel exit is in Iran — your real location is exposed.":
        "خروجی تونل در ایران است — موقعیت واقعی‌ات فاش شده.",
    "The tunnel exit matches your real IP — traffic is not going through the tunnel.":
        "خروجی تونل با IP واقعی‌ات یکی است — ترافیک از تونل رد نمی‌شود.",
    "DNS may leak: some resolvers are still outside the tunnel.":
        "DNS ممکن است نشت کند: بعضی از ریزولورها هنوز بیرون از تونل هستند.",
    "IPv6 may leak: an IPv6 default route is outside the tunnel.":
        "IPv6 ممکن است نشت کند: یک مسیر پیش‌فرض IPv6 بیرون از تونل است.",

    # -- F1: Security settings page -----------------------------------------
    "Kill switch": "کیل‌سوئیچ",
    "IPv6": "IPv6",
    "Blocked": "مسدود",
    "Not blocked": "مسدود نیست",
    "OS firewall": "فایروالِ سیستم",
    "Not supported": "پشتیبانی نمی‌شود",
    "Inactive": "غیرفعال",
    "Leak check": "بررسی نشت",
    "Not run": "اجرا نشده",
    "Strict mode": "حالت سخت‌گیرانه",
    "Protect the default AI list": "حفظ فهرست پیش‌فرض هوش مصنوعی",
    "No direct at all": "اصلاً مستقیم نباشد",
    "No-direct mode routes every site through the tunnel, including Iranian sites. Iranian sites will be slower and some may be blocked.":
        "حالت بدون مستقیم، همهٔ سایت‌ها را از تونل رد می‌کند، از جمله سایت‌های ایرانی. سایت‌های ایرانی کندتر می‌شوند و بعضی ممکن است بسته شوند.",
    "Extra protected domains (one per line)": "دامنه‌های محافظت‌شدهٔ اضافه (هر خط یک مورد)",
    "Reset": "بازنشانی",
    "Notify me of a finding": "اگر چیزی پیدا شد خبرم کن",
    "Run check now": "همین حالا بررسی کن",
    "Check the tunnel exit": "بررسی خروجی تونل",
    "OS firewall lockdown": "قفل فایروالِ سیستم",
    "Allow the local network": "اجازه به شبکهٔ محلی",
    "Route system services through the tunnel": "عبور سرویس‌های سیستم از تونل",
    "Password-free start": "شروع بدون گذرواژه",
    "Connect first to run the leak check.": "برای اجرای بررسی نشت اول وصل شو.",
    "Could not verify the tunnel exit.": "نمی‌توانم خروجی تونل را تأیید کنم.",
    "Uninstall helper": "حذف کمک‌کننده",
    "Install helper": "نصب کمک‌کننده",
    "Helper removed.": "کمک‌کننده حذف شد.",
    "Could not remove the helper.": "کمک‌کننده حذف نشد.",
    "Keep your real IP away from AI sites: the kill switch, strict mode, the leak check and the OS firewall.":
        "IP واقعی‌ات را از سایت‌های هوش مصنوعی دور نگه می‌دارد: کیل‌سوئیچ، حالت سخت‌گیرانه، بررسی نشت و فایروالِ سیستم.",
    "Worried your real IP is leaking? Start here.": "نگران نشت IP واقعی‌ات هستی؟ از اینجا شروع کن.",
    "Sends AI sites (ChatGPT, Claude, Gemini and more) always through the tunnel, ahead of every 'direct' rule such as Iran-direct or your bypass lists, and resolves their names through the tunnel. Edit the list below.":
        "سایت‌های هوش مصنوعی (ChatGPT، Claude، Gemini و بقیه) را همیشه از تونل رد می‌کند، جلوتر از هر قانون «مستقیم» مثل ایران-مستقیم یا فهرست‌های دور‌زدنت، و اسم‌هایشان را هم از تونل حل می‌کند. فهرست را پایین‌تر ویرایش کن.",
    "Keep your AI accounts from ever seeing your real IP.": "حساب‌های هوش مصنوعی‌ات هرگز IP واقعی‌ات را نبینند.",
    "Always include the built-in list of AI services (ChatGPT, Claude, Gemini and more) in the protected names.":
        "فهرست داخلی سرویس‌های هوش مصنوعی (ChatGPT، Claude، Gemini و بقیه) همیشه در فهرست محافظت‌شده‌ها باشد.",
    "Turn off only if you manage the list yourself.": "فقط اگر خودت فهرست را مدیریت می‌کنی خاموشش کن.",
    "Turns every 'direct' rule off so nothing can leave with your real IP. Iranian sites become slower or may not open.":
        "همهٔ قوانین «مستقیم» را خاموش می‌کند تا هیچ‌چیز با IP واقعی‌ات بیرون نرود. سایت‌های ایرانی کندتر می‌شوند یا ممکن است باز نشوند.",
    "The strongest strict setting — use it only when you need it.": "سخت‌گیرانه‌ترین حالت — فقط وقتی لازم داری روشنش کن.",
    "Your own names to always send through the tunnel, one per line. The default AI list is shown when this is empty.":
        "اسم‌های خودت که همیشه از تونل رد شوند، هر خط یک مورد. وقتی این خالی است، فهرست پیش‌فرض هوش مصنوعی نشان داده می‌شود.",
    "Add a service the built-in list does not cover yet.": "سرویسی که هنوز در فهرست داخلی نیست را اضافه کن.",
    "Clears your extra list so only the default AI list is protected.": "فهرست اضافه‌ات را پاک می‌کند تا فقط فهرست پیش‌فرض هوش مصنوعی محافظت شود.",
    "Back to the built-in list.": "بازگشت به فهرست داخلی.",
    "After connecting, checks that the exit really is the tunnel and warns if it is Iran or your real IP. Your full IP is never saved or shown, only a masked form.":
        "بعد از وصل شدن، بررسی می‌کند که خروجی واقعاً تونل است و اگر ایران یا IP واقعی‌ات باشد هشدار می‌دهد. IP کاملت هرگز ذخیره یا نشان داده نمی‌شود، فقط شکل ماسک‌خورده‌اش.",
    "Catches a tunnel that quietly stops working.": "تونلی که بی‌سروصدا از کار می‌افتد را می‌گیرد.",
    "Also sends an OS notification when the leak check finds a problem, on top of the in-app status.":
        "وقتی بررسی نشت مشکلی پیدا کند، علاوه بر وضعیت داخل برنامه، یک اعلان هم می‌فرستد.",
    "Get pinged the moment something leaks.": "همان لحظه‌ای که چیزی نشت می‌کند خبرت کنم.",
    "Runs the leak check right now and shows the result here.": "همین حالا بررسی نشت را اجرا می‌کند و نتیجه را اینجا نشان می‌دهد.",
    "Want to be sure before you trust a new server?": "قبل از اعتماد به یک سرور جدید مطمئن می‌خواهی شوی؟",
    "The system itself drops anything outside the tunnel, even if the app crashes or Xray dies. Strongest, but if something goes wrong you can lose internet until you restart the app. Protection while the app is closed lasts only until the next launch.":
        "خودِ سیستم هر چیزی که بیرون از تونل باشد را رها می‌کند، حتی اگر برنامه کرش کند یا Xray بمیرد. قوی‌ترین لایه است، ولی اگر چیزی خراب شود تا دوباره برنامه را باز کنی اینترنتت قطع می‌ماند. محافظت در حالتی که برنامه بسته است فقط تا راه‌اندازی بعدی دوام دارد.",
    "The strongest layer — and the one that can cut you off.": "قوی‌ترین لایه — و همانی که ممکن است تو را قطع کند.",
    "Lets traffic to your own LAN and link-local addresses through the lockdown, so printers and home devices keep working.":
        "ترافیک به شبکهٔ محلی و آدرس‌های link-local خودت را از قفل عبور می‌دهد تا پرینتر و دستگاه‌های خانه کار کنند.",
    "Keep it on unless you have a reason to block the LAN.": "مگر اینکه دلیلی برای مسدود کردن شبکهٔ محلی داشته باشی، روشن بگذار.",
    "Some macOS services (Siri, iCloud, Apple search) connect over Wi-Fi directly and skip the tunnel, so they see your real location. This sends them through the tunnel too; Iranian sites still go direct. Takes effect on the next connect.":
        "بعضی سرویس‌های macOS (Siri، iCloud، جست‌وجوی Apple) مستقیم از Wi-Fi وصل می‌شوند و از تونل رد نمی‌شوند، برای همین موقعیت واقعی‌ات را می‌بینند. این گزینه آن‌ها را هم از تونل رد می‌کند؛ سایت‌های ایرانی مثل قبل مستقیم می‌روند. از اتصال بعدی اعمال می‌شود.",
    "Turn on if Siri or Apple Intelligence says there is a network issue.":
        "اگر Siri یا Apple Intelligence گفت مشکل شبکه هست، روشنش کن.",
    "Installs a small background helper once (one password) so the app opens without asking again. Uninstall any time here.":
        "یک‌بار یک کمک‌کنندهٔ کوچک در پس‌زمینه نصب می‌کند (یک‌بار گذرواژه) تا برنامه دیگر بدون پرسیدن باز شود. هر وقت خواستی همین‌جا حذفش کن.",
    "Stop being asked for your password on every launch.": "دیگر هر بار که باز می‌کنی گذرواژه‌ات را نپرسند.",
    "What this does not cover: Serverless-only mode always uses your real IP; nothing is protected before you connect or after you disconnect; apps with their own tunnels are out of scope.":
        "چه چیزهایی را نمی‌پوشاند: حالت «فقط سرورلس» همیشه از IP واقعی‌ات استفاده می‌کند؛ قبل از وصل شدن و بعد از قطع شدن هیچ‌چیز محافظت نمی‌شود؛ برنامه‌هایی که تونلِ خودشان را دارند خارج از محدوده‌اند.",
    "The OS firewall lockdown, the strongest layer. It is off by default because it can cut your internet if something goes wrong.":
        "قفل فایروالِ سیستم، قوی‌ترین لایه. پیش‌فرض خاموش است چون اگر چیزی خراب شود ممکن است اینترنتت را قطع کند.",
    "Expand to turn it on.": "برای روشن کردن باز کن.",
    "Your own names, one per line": "اسم‌های خودت، هر خط یکی",
    "Always protected (built-in AI list)": "همیشه محافظت‌شده (لیست آماده‌ی هوش مصنوعی)",
    "Network changed": "شبکه عوض شد",
    "Reconnecting on {name}.": "در حال اتصال دوباره از {name}.",
    "Off: sushTun asks for your password every time it opens.": "خاموش: sushTun هر بار که باز می‌شه پسورد می‌خواد.",

    # -- self-healing and IPv6 (security page) ------------------------------
    "Reconnect by itself when the VPN drops":
        "اتصال دوبارهٔ خودکار وقتی VPN قطع می‌شود",
    "Come back to a working tunnel without touching anything.":
        "بدون این‌که کاری کنی، اتصال خودش برمی‌گردد.",
    "Watches the tunnel every 20 seconds and rebuilds it when it stops answering, "
    "so a dropped VPN comes back without you pressing anything. The server you "
    "connected to is the one it reconnects to.":
        "هر ۲۰ ثانیه بررسی می‌کند که تونل واقعاً کار می‌کند یا نه، و اگر جواب "
        "نداد آن را دوباره می‌سازد. همیشه به همان سروری وصل می‌شود که خودت "
        "انتخاب کرده بودی.",
    "Switch to another server when this one is dead":
        "رفتن به سرور دیگر وقتی این سرور جواب نمی‌دهد",
    "Your exit country may change.": "ممکن است کشور خروجی عوض شود.",
    "Prefer a working server over the one you picked.":
        "وقتی وصل ماندن برایت مهم‌تر از سرور انتخابی است.",
    "When two reconnects to the same server in a row fail, moves to the fastest "
    "other server you have tested. Without it the app keeps trying the same "
    "server forever.":
        "اگر دو بار اتصال دوباره به همین سرور نتیجه ندهد، به سریع‌ترین سرور "
        "دیگری که تست کرده‌ای وصل می‌شود. اگر خاموش باشد، برنامه فقط همین "
        "سرور را امتحان می‌کند.",
    "Block IPv6 while connected": "بستن IPv6 هنگام اتصال",
    "The tunnel carries IPv4 only.": "تونل فقط از IPv4 پشتیبانی می‌کند.",
    "Stop IPv6 from leaking your real address.":
        "جلوگیری از لو رفتن آدرس واقعی از راه IPv6.",
    "The tunnel is IPv4-only, so an IPv6 address would leave in the clear and show "
    "sites your real location. Blocking IPv6 keeps every request on the tunnel. "
    "Applies on the next connect.":
        "تونل فقط از IPv4 پشتیبانی می‌کند؛ پس اگر شبکه‌ات IPv6 داشته باشد، "
        "بعضی سایت‌ها می‌توانند آدرس واقعی‌ات را ببینند. با روشن بودن این گزینه "
        "IPv6 بسته می‌شود. از اتصال بعدی اعمال می‌شود.",

    # -- AI lock (security page) --------------------------------------------
    "Reach AI services only through the tunnel (AI lock)":
        "سرویس‌های هوش مصنوعی فقط از تونل (قفل هوش مصنوعی)",
    "Works even when the VPN is off.": "حتی وقتی VPN خاموش است کار می‌کند.",
    "Keeps AI services off your real IP, on or off the VPN.":
        "سرویس‌های هوش مصنوعی را از IP واقعی‌تان دور نگه می‌دارد، چه VPN روشن باشد چه خاموش.",
    "Turning the AI lock on…": "قفل هوش مصنوعی روشن می‌شود…",
    "Turning the AI lock off…": "قفل هوش مصنوعی خاموش می‌شود…",
    "AI lock is on. Connect once so the tunnel can learn the addresses it has to block.":
        "قفل هوش مصنوعی روشن است. یک بار وصل شوید تا تونل بتواند آدرس‌هایی را که باید مسدود کند یاد بگیرد.",
    "AI lock is off. AI services can be reached directly again.":
        "قفل هوش مصنوعی خاموش است. سرویس‌های هوش مصنوعی دوباره مستقیم در دسترس‌اند.",
    "What it does: when it is on, AI services (ChatGPT/OpenAI, Claude/Anthropic, Gemini, Perplexity, Grok, Mistral, DeepSeek and others, plus the domains you added in Strict mode) can only be reached through the tunnel, whether the VPN is connected or not, after you close sushTun and after a reboot. The rest of the internet keeps working.":
        "چه کاری می‌کند: وقتی روشن باشد، سرویس‌های هوش مصنوعی (ChatGPT/OpenAI، Claude/Anthropic، Gemini، Perplexity، Grok، Mistral، DeepSeek و بقیه، به‌علاوه دامنه‌هایی که در حالت سخت‌گیرانه اضافه کرده‌اید) فقط از تونل در دسترس‌اند؛ چه VPN وصل باشد چه نباشد، چه sushTun را بسته باشید چه بعد از راه‌اندازی دوباره. بقیهٔ اینترنت به کار خودش ادامه می‌دهد.",
    "How it works: while the tunnel is disconnected, their names are pointed nowhere in the system hosts file, and their known IP addresses are blocked in the OS firewall on every interface except the tunnel. The addresses are learned only through the tunnel, so connect once after turning this on.":
        "چطور کار می‌کند: وقتی تونل قطع است، نام‌هایشان در فایل hosts سیستم به هیچ‌جا اشاره نمی‌کند و آدرس‌های IP شناخته‌شده‌شان در فایروال سیستم روی همهٔ رابط‌ها به‌جز تونل مسدود می‌شود. آدرس‌ها فقط از تونل یاد گرفته می‌شوند، پس بعد از روشن کردن این گزینه یک بار وصل شوید.",
    "Limits: a brand-new address may not be known yet. Gemini shares its addresses with Google, so it is blocked by name only, and a browser that uses its own secure DNS can get around that. Turn this off here before you remove sushTun.":
        "محدودیت‌ها: ممکن است یک آدرس کاملاً جدید هنوز شناخته نشده باشد. Gemini آدرس‌هایش را با Google شریک است، پس فقط با نام مسدود می‌شود و مرورگری که DNS امن خودش را استفاده می‌کند می‌تواند از آن بگذرد. قبل از حذف sushTun این گزینه را همین‌جا خاموش کنید.",

    # -- Network page ------------------------------------------------------
    "Connections": "اتصال‌ها",
    "Connections:": "اتصال‌ها:",
    "Who carries what": "هر مقصد از کجا رد می‌شود",
    "Who carries what:": "هر مقصد از کجا رد می‌شود:",
    "Destination": "مقصد",
    "Goes through": "از راه",
    "Owner": "مال",
    "Metric": "متریک",
    "System": "سیستم",
    "VPN": "VPN",
    "Show all": "نمایش همه",
    "Show details": "نمایش جزئیات",
    "Copy report": "کپی گزارش",
    "Copy address": "کپی آدرس",
    "Copy row": "کپی ردیف",
    "Include my addresses": "آدرس‌های من هم باشد",
    "Up": "روشن",
    "Down": "خاموش",
    "MTU {n}": "MTU {n}",
    "Loading the network…": "در حال بارگذاری شبکه…",
    "Could not read the network.": "شبکه را نتوانستم بخوانم.",
    "You are offline.": "آفلاین هستی.",
    "Internet is blocked until the tunnel is back.":
        "اینترنت تا وصل شدن دوباره‌ی تونل بسته است.",
    "No route carries the traffic yet.": "هنوز راهی به اینترنت نیست.",
    "No interfaces found.": "رابطی پیدا نشد.",
    "and {n} more": "و {n} مورد دیگر",
    "Traffic leaves through {owner}, over {kind}.":
        "ترافیکت از {owner} رد می‌شود ({kind}).",
    "Traffic leaves through sushTun, over {uplink}.":
        "ترافیکت از sushTun رد می‌شود، روی {uplink}.",
    "your network": "شبکه‌ات",
    "{prefix} is already the default on {iface}.":
        "{prefix} از قبل پیش‌فرض روی {iface} است.",
    "{prefix} overlaps another VPN's route on {iface}.":
        "یک VPN دیگر ({iface}) هم رنج {prefix} را می‌خواهد.",
    "{prefix} overlaps your local network on {iface}.":
        "{prefix} با شبکهٔ محلی‌ات روی {iface} هم‌پوشانی دارد.",
    "Shows only the routes whose destination, interface or owner contains what you type.":
        "فقط مسیرهایی را نشان می‌دهد که مقصد، رابط یا مالکشان چیزی دارد که تایپ می‌کنی.",
    "Type \"192.168\" to see only the local-network routes.":
        "«192.168» را تایپ کن تا فقط مسیرهای شبکهٔ محلی را ببینی.",
    "Adds the technical columns (metric and gateway) to the route table.":
        "ستون‌های فنی (متریک و دروازه) را به جدول مسیرها اضافه می‌کند.",
    "Need the exact numbers? Show details.":
        "به عدد دقیق نیاز داری؟ جزئیات را نشان بده.",
    "Puts a text report of the whole network on your clipboard.":
        "یک گزارش متنی از کل شبکه روی کلیپ‌بوردت می‌گذارد.",
    "Paste it into a message when someone asks how your network looks.":
        "وقتی کسی می‌پرسد شبکه‌ات چطور است، آن را در یک پیام جای‌گذاری کن.",
    "Reads the network again, right now.":
        "همین حالا شبکه را دوباره می‌خواند.",
    "Changed something outside the app? Refresh to see it.":
        "چیزی بیرون برنامه عوض کردی؟ برای دیدنش بازخوانی کن.",
    "Shows the loopback and idle virtual interfaces too.":
        "رابط‌های loopback و مجازیِ بی‌کار را هم نشان می‌دهد.",
    "Curious about every interface? Show all.":
        "کنجکاوی همهٔ رابط‌ها را ببینی؟ همه را نشان بده.",
    "Puts your own IP addresses in the copied report. Off, they are replaced with x.x.x.x so the report stays shareable.":
        "آدرس‌های IP خودت را در گزارشِ کپی‌شده می‌گذارد. وقتی خاموش است با x.x.x.x جایگزین می‌شوند تا گزارش قابل اشتراک بماند.",
    "Sharing the report with a friend? Leave this off.":
        "می‌خواهی گزارش را برای دوستی بفرستی؟ این را خاموش بگذار.",
    "Puts this route's destination on your clipboard.":
        "مقصد این مسیر را روی کلیپ‌بوردت می‌گذارد.",
    "Paste it into a ping to test just this network.":
        "آن را در یک ping جای‌گذاری کن تا فقط همین شبکه را امتحان کنی.",
    "Puts the whole row (destination, interface, owner) on your clipboard.":
        "کل ردیف (مقصد، رابط، مالک) را روی کلیپ‌بوردت می‌گذارد.",
    "Handy for a message about one route.":
        "برای یک پیام دربارهٔ یک مسیر مناسب است.",
    "Which interface carries your traffic, and which route owns each destination.":
        "کدام رابط ترافیکت را می‌برد و کدام مسیر هر مقصد را مالک است.",
    "Wondering whether a site goes through the tunnel? Look here.":
        "می‌خواهی بدانی یک سایت از تونل رد می‌شود یا نه؟ اینجا را ببین.",
    "wifi": "وای‌فای",
    "ethernet": "اترنت",
    "vpn": "VPN",
    "virtual": "مجازی",
    "loopback": "لوپ‌بک",
    "other": "سایر",
    # -- ui/route_map.py --------------------------------------------------
    # "Hotspot", "Up", "Off", "Failed" and "Blocked" already exist above;
    # only the two the accessible name adds are new here.
    "This computer": "این کامپیوتر",
    "Paste a link": "لینک رو بچسبون",
    "Scan a QR code": "کد QR رو اسکن کن",
    "Open a file (.conf, .ovpn)": "فایل رو باز کن \u2066.conf / .ovpn\u2069",
    "Connecting": "در حال اتصال",
    "Retrying": "تلاش دوباره",
    "Hotspot station": "ایستگاه هات‌اسپات",

    # -- server right-click menu: use a server at the same time -----------
    "Connect to this server": "اتصال به این سرور",
    "Makes this the active server and connects in one click, so everything on this "
    "computer uses it.":
        "این سرور را فعال می‌کند و در یک کلیک وصل می‌شود؛ بعد از آن هر برنامه‌ای روی "
        "این کامپیوتر از همین سرور استفاده می‌کند.",
    "Found a quick one? Right-click it and connect.":
        "سرور سریع‌تری پیدا کردی؟ روی آن راست‌کلیک کن و وصل شو.",
    "Use at the same time": "استفادهٔ هم‌زمان",
    "Ways to use this server besides the main connection: a port of its own, some "
    "sites of their own, or a chain.":
        "راه‌های استفاده از این سرور غیر از اتصال اصلی: یک پورت جدا برای خودش، چند "
        "سایت جدا، یا یک زنجیره.",
    "One app on its own port while the rest stays on the tunnel.":
        "یک برنامه روی پورت خودش، در حالی که بقیه روی تونل می‌مانند.",
    "Local proxy on a port…": "پروکسی محلی روی یک پورت…",
    "A port of its own on 127.0.0.1, speaking SOCKS5 and HTTP, that always leaves "
    "through this server.":
        "یک پورت جدا روی 127.0.0.1 که هم SOCKS5 و هم HTTP می‌فهمد و همیشه از همین "
        "سرور بیرون می‌رود.",
    "Give your download manager a port and keep the rest.":
        "به دانلودمنیجرت یک پورت بده و بقیه را نگه دار.",
    "Send sites through this server…": "فرستادن سایت‌ها از این سرور…",
    "Lists the sites that always leave through this server; every other site is "
    "untouched.":
        "سایت‌هایی که همیشه از همین سرور بیرون می‌روند را فهرست می‌کند؛ بقیهٔ سایت‌ها "
        "دست‌نخورده می‌مانند.",
    "The sites that only open from this country.":
        "سایت‌هایی که فقط از این کشور باز می‌شوند.",
    "Add to chain…": "افزودن به زنجیره…",
    "Adds this server as the last hop of a chain, or starts a new chain with it.":
        "این سرور را به‌عنوان آخرین حلقهٔ یک زنجیره اضافه می‌کند، یا با آن زنجیرهٔ "
        "تازه‌ای می‌سازد.",
    "A relay inside the country, then this server abroad.":
        "اول یک رله داخل کشور، بعد این سرور خارج از کشور.",
    "Local proxy: {url}": "پروکسی محلی: {url}",
    "Local proxy — {name}": "پروکسی محلی — {name}",
    "Apps on this computer use it as socks5://127.0.0.1:{port}, or as an HTTP proxy "
    "on the same port. No password: only this computer can reach it.":
        "برنامه‌های این کامپیوتر با socks5://127.0.0.1:{port} یا به‌عنوان پروکسی HTTP "
        "روی همان پورت از آن استفاده می‌کنند. بدون رمز: فقط همین کامپیوتر می‌تواند "
        "به آن برسد.",
    "A port of its own for this server, so one app can use it while everything else "
    "keeps the main connection.":
        "یک پورت جدا برای این سرور، تا یک برنامه از آن استفاده کند در حالی که همه "
        "چیز دیگر اتصال اصلی را نگه می‌دارند.",
    "Point your download manager at it and the rest stays on the tunnel.":
        "دانلودمنیجرت را به آن وصل کن و بقیه روی تونل می‌مانند.",
    "The local port this server listens on, on 127.0.0.1 only. The first free one "
    "from 10820 is offered.":
        "پورت محلی‌ای که این سرور روی آن گوش می‌دهد، فقط روی 127.0.0.1. اولین پورت "
        "آزاد از 10820 پیشنهاد می‌شود.",
    "Leave the offered number unless another program has it.":
        "همان عدد پیشنهادی را بگذار، مگر برنامهٔ دیگری آن را گرفته باشد.",
    "Puts both addresses on your clipboard: socks5://127.0.0.1:PORT and "
    "http://127.0.0.1:PORT.":
        "هر دو نشانی را روی کلیپ‌بورد می‌گذارد: socks5://127.0.0.1:PORT و "
        "http://127.0.0.1:PORT.",
    "Paste it into an app that asks for a proxy.":
        "آن را در برنامه‌ای که پروکسی می‌خواهد پیست کن.",
    "Drops this port; the server stays in your list.":
        "این پورت را برمی‌دارد؛ سرور در فهرستت می‌ماند.",
    "Retire a port you no longer point an app at.":
        "پورتی را که دیگر به آن چیزی وصل نیست کنار بگذار.",
    "Port {port} is already in use.": "پورت {port} از قبل استفاده می‌شود.",
    "Send sites through {name}": "فرستادن سایت‌ها از {name}",
    "Send sites through": "فرستادن سایت‌ها",
    "Write at least one site.": "حداقل یک سایت بنویس.",
    "One site per line. A pasted link keeps its address; every other site is "
    "untouched.":
        "هر خط یک سایت. اگه لینک پیست کنی، فقط آدرس سایت نگه داشته می‌شود؛ بقیهٔ "
        "سایت‌ها دست‌نخورده می‌مانند.",
    "The sites listed here always leave through this server; every other site stays "
    "as your routing decides.":
        "سایت‌هایی که اینجا فهرست می‌شوند همیشه از همین سرور بیرون می‌روند؛ بقیهٔ "
        "سایت‌ها طبق مسیریابی خودت می‌مانند.",
    "Add the sites that only open from this country.":
        "سایت‌هایی که فقط از این کشور باز می‌شوند را اضافه کن.",
    "The sites that leave through this server, one per line. Paste links or plain "
    "addresses; both work.":
        "سایت‌هایی که از همین سرور بیرون می‌روند، هر خط یکی. لینک یا نشانی ساده "
        "پیست کن؛ هر دو کار می‌کنند.",
    "Paste a whole list from a note and trim it here.":
        "یک فهرست کامل را از یادداشت پیست کن و همین‌جا کوتاه کن.",
    "A site belongs to one server only, so any one another server already has is "
    "named here and offered to move.":
        "هر سایت فقط به یک سرور تعلق دارد، پس هر کدام را که سرور دیگری دارد همین‌جا "
        "نام برده می‌شود و پیشنهاد می‌شود منتقل شود.",
    "Two servers both claim a site? Move it to the one you want.":
        "دو سرور یک سایت را با هم ادعا می‌کنند؟ آن را به همان سروری که می‌خواهی منتقل کن.",
    "{site} already goes through {owner}. Saving moves it here.":
        "{site} از قبل از {owner} رد می‌شود. با ذخیره، به اینجا منتقل می‌شود.",
    "Add to a chain": "افزودن به زنجیره",
    "New chain with this server": "زنجیرهٔ تازه با این سرور",
    "The chain to add this server to as the last hop, or a new chain that starts with "
    "it.":
        "زنجیره‌ای که این سرور به‌عنوان آخرین حلقهٔ آن اضافه شود، یا زنجیرهٔ تازه‌ای "
        "که با آن شروع می‌شود.",
    "A relay inside the country first, then this server abroad.":
        "اول یک رله داخل کشور، بعد این سرور خارج از کشور.",
    "What stops this chain from working, if anything.":
        "چه چیزی مانع کار این زنجیره می‌شود، اگر چیزی باشد.",
    "A hop with no address? It is named here.":
        "یک حلقه بی‌نشانی؟ همین‌جا نام برده می‌شود.",
    "This server's extras changed": "تنظیمات این سرور عوض شد",
    "Local proxy: port {port} is already used by a local proxy port.":
        "پروکسی محلی: پورت {port} یک پورت پروکسی محلی دیگر است.",
    # -- Hotspot: protection ------------------------------------------------
    "Windows shares the hotspot itself, and it is not known whether its firewall "
    "can see that traffic, so the protection is Linux only.":
        "خودِ ویندوز هات‌اسپات را به اشتراک می‌گذارد و معلوم نیست فایروالش آن ترافیک را "
        "ببیند، پس محافظت فقط برای لینوکس است.",
    "Protection": "محافظت",
    "What the devices on the hotspot may reach: ranges, ports, sites and single "
    "devices, for those devices only.":
        "دستگاه‌های روی هات‌اسپات به چه چیزهایی می‌رسند: رنج‌ها، پورت‌ها، سایت‌ها و "
        "تک‌تک دستگاه‌ها، فقط برای همان دستگاه‌ها.",
    "Protect what they reach": "محافظت از چیزی که به آن می‌رسند",
    "Blocks the ranges, ports, sites and devices you list below for everything "
    "joined to the hotspot. This computer and its own connections are never affected.":
        "رنج‌ها، پورت‌ها، سایت‌ها و دستگاه‌هایی را که پایین‌تر فهرست می‌کنی برای همه‌ی "
        "دستگاه‌های متصل به هات‌اسپات مسدود می‌کند. این کامپیوتر و اتصال‌های خودش هیچ‌وقت "
        "تحت تأثیر قرار نمی‌گیرند.",
    "Keep guests on the tunnel without letting them into your LAN.":
        "مهمان‌ها را روی تونل نگه دار، بدون این‌که آن‌ها را به شبکه‌ی خودت راه بدهی.",
    "Keep guests out of my home network": "مهمان‌ها از شبکه‌ی خانه‌ام بیرون بمانند",
    "The private addresses, this computer's own network and everything else on it.":
        "آدرس‌های خصوصی، شبکه‌ی خودِ این کامپیوتر و هر چیز دیگری روی آن.",
    "Drops everything a guest sends to a private address: the home network, this "
    "computer's own services and the printers on it. The internet still goes through "
    "the tunnel.":
        "هر چیزی را که مهمان به یک آدرس خصوصی می‌فرستد رد می‌کند: شبکه‌ی خانه، سرویس‌های "
        "خودِ این کامپیوتر و پرینترهای روی آن. اینترنت همان‌طور از تونل رد می‌شود.",
    "Turn this on for a guest who should not see your NAS.":
        "برای مهمانی که نباید NAS خودت را ببیند این را روشن کن.",
    "Blocked ranges (one per line)": "رنج‌های مسدود (هر خط یکی)",
    "Address ranges no device on the hotspot may reach. A home router's own "
    "network, a printer's, a NAS: one range per line.":
        "رنج‌های آدرسی که هیچ دستگاهی روی هات‌اسپات نباید به آن‌ها برسد. شبکه‌ی خودِ "
        "روتر خانه، پرینتر، NAS: هر خط یک رنج.",
    "192.168.1.0/24 keeps the guests out of your home network.":
        "«192.168.1.0/24» مهمان‌ها را از شبکه‌ی خانه‌ات بیرون نگه می‌دارد.",
    "Blocked ports (one per line)": "پورت‌های مسدود (هر خط یکی)",
    "Ports no device on the hotspot may reach, whatever the address. One per line: "
    "a single port (25) or a range (6881-6889), and /tcp or /udp when only one of "
    "them is meant.":
        "پورت‌هایی که هیچ دستگاهی روی هات‌اسپات نباید به آن‌ها برسد، هر آدرسی که باشند. "
        "هر خط یکی: یک پورت تنها (25) یا یک رنج (6881-6889)، و /tcp یا /udp وقتی فقط "
        "یکی از آن‌ها مقصود است.",
    "6881-6889/udp stops the torrent traffic.": "«6881-6889/udp» ترافیک تورنت را می‌بندد.",
    "Blocked sites (one per line)": "سایت‌های مسدود (هر خط یکی)",
    "Site names no device on the hotspot may reach, one per line: the site and "
    "its subdomains. A device that looks names up over DNS through HTTPS (DoH) "
    "still gets around it.":
        "نام سایت‌هایی که هیچ دستگاهی روی هات‌اسپات نباید به آن‌ها برسد، هر خط یکی: "
        "آن سایت و زیردامنه‌هایش. دستگاهی که نام‌ها را با DNS روی HTTPS (DoH) "
        "جست‌وجو کند هنوز از این رد می‌شود.",
    "example.com blocks that site for every guest.":
        "«example.com» آن سایت را برای همه‌ی مهمان‌ها مسدود می‌کند.",
    "Joined devices": "دستگاه‌های متصل",
    "Read from the hotspot's own lease file.": "از فایل lease خودِ هات‌اسپات خوانده می‌شود.",
    "Reads the devices joined to the hotspot right now, so one of them can be "
    "blocked on its own.":
        "دستگاه‌هایی که همین حالا به هات‌اسپات وصل‌اند را می‌خواند، تا بتوانی یکی از آن‌ها "
        "را جداگانه مسدود کنی.",
    "A friend's phone is here? Block it before it roams off.":
        "گوشی دوستت این‌جاست؟ قبل از این‌که برود مسدودش کن.",
    "Blocks or unblocks this device on the hotspot, whatever the lists say. A "
    "phone uses a random address for each network and can change it, so this is "
    "a convenience, not security: changing the hotspot password is the sure way.":
        "این دستگاه را روی هات‌اسپات مسدود یا باز می‌کند، صرف‌نظر از فهرست‌ها. "
        "گوشی برای هر شبکه یک آدرس تصادفی استفاده می‌کند و می‌تواند عوضش کند، "
        "پس این یک راحتی است نه امنیت: عوض کردن رمز هات‌اسپات راه مطمئن‌تر است.",
    "Someone left? Block their phone.": "کسی رفت؟ گوشی‌اش را مسدود کن.",
    "Unblock": "باز کردن مسدودیت",
    "Nothing is blocked yet. Add a range, a port, a site or a device below.":
        "هنوز چیزی مسدود نشده. یک رنج، پورت، سایت یا دستگاه پایین‌تر اضافه کن.",
    "The hotspot will restart to apply the new sites.":
        "هات‌اسپات برای اعمال سایت‌های جدید دوباره راه می‌افتد.",
    "The hotspot protection could not be changed; the old rules are still on. "
    "{why}":
        "محافظت هات‌اسپات عوض نشد؛ قانون‌های قبلی هنوز سر جایشان‌اند. {why}",
    "The hotspot could not start again. {why}":
        "هات‌اسپات دوباره راه نیفتاد. {why}",
    "{name} · {ip}": "{name} · {ip}",
    "{line} is {why}": "{line} این است که {why}",
    "Hotspot protection: {why}": "محافظت هات‌اسپات: {why}",

    # -- routes_state.py / lane_dialog.py: the Routes page ------------------
    "OpenVPN": "OpenVPN",
    "WireGuard": "WireGuard",
    "Main server": "سرور اصلی",
    "Dropped": "قطع شد",
    "Your own IP": "با IP خودت",
    "Nowhere": "هیچ‌جا",
    "Connecting…": "در حال اتصال…",
    "All other traffic": "بقیهٔ اینترنت",
    "Your local network": "شبکهٔ محلی",
    "Iranian sites": "سایت‌های ایرانی",
    "Iranian addresses": "آدرس‌های ایرانی",
    "Russian sites": "سایت‌های روسی",
    "Russian addresses": "آدرس‌های روسی",
    "Chinese sites": "سایت‌های چینی",
    "Chinese addresses": "آدرس‌های چینی",
    "Ads and trackers": "تبلیغات و ردیاب‌ها",
    # The ready-made site groups (core/sitepresets.py): tr() is called on
    # their names through a variable, so these five keys are read off the
    # module by tests/test_i18n_coverage.py, not by the AST scan.
    "AI sites": "سایت‌های هوش مصنوعی",
    "YouTube": "یوتیوب",
    "Instagram": "اینستاگرام",
    "Telegram": "تلگرام",
    "GitHub": "گیت‌هاب",
    "{shown} and {more} more": "{shown} و {more} مورد دیگه",
    "{n} devices": "{n} دستگاه",
    "That file is too big to read ({mb} MB).":
        "این فایل خیلی بزرگه و خونده نمی‌شه ({mb} مگابایت).",
    "This is not a .conf with an [Interface] or a .ovpn.":
        "این فایل نه .conf وایرگارده (با بخش [Interface]) نه .ovpn.",
    "Add a tunnel": "افزودن تونل",
    "Choose file…": "انتخاب فایل…",
    "Reads a WireGuard .conf or an OpenVPN .ovpn. The file is read once; only what "
    "the lane needs is kept.":
        "یه .conf وایرگارد یا .ovpn می‌خونه. فایل فقط یه بار خونده می‌شه و فقط چیزی "
        "که تونل لازم داره نگه داشته می‌شه.",
    "Your provider sent you a file? Choose it here.":
        "برات فایل فرستادن؟ همین‌جا انتخابش کن.",
    "The name this tunnel gets on the Routes page and in the list.":
        "اسمی که این تونل توی صفحهٔ مسیرها و فهرست داره.",
    'Call it "Office" so you know which one it is.':
        "مثلاً بذار «شرکت» که بدونی کدومه.",
    "The address the tunnel dials. Read from the file when it names one; type it "
    "when it does not.":
        "آدرسی که تونل بهش وصل می‌شه. اگه توی فایل باشه خودش خونده می‌شه، وگرنه خودت "
        "بنویس.",
    "The address your provider's file has.": "همون آدرسی که توی فایلته.",
    "Ranges that go through this tunnel": "رنج‌هایی که از این تونل رد می‌شن",
    "Only these ranges use the tunnel. Everything else keeps the main connection, "
    "so a full-tunnel file carries just what you tick.":
        "فقط همین رنج‌ها از این تونل می‌رن و بقیه روی اتصال اصلی می‌مونه. پس حتی "
        "فایلی که کل اینترنت رو می‌خواد هم فقط چیزی که تیک بزنی رو می‌بره.",
    "Tick the networks you want on the other side.":
        "شبکه‌هایی که اون طرف لازم داری رو تیک بزن.",
    "This file names no range. Type one below.":
        "توی این فایل رنجی نیست. پایین یکی بنویس.",
    "Editing {name}": "ویرایش {name}",
    "No file chosen yet.": "هنوز فایلی انتخاب نشده.",
    "The file has no [Peer] section.": "این فایل بخش [Peer] نداره.",
    "The user name the server checks.": "نام کاربری‌ای که سرور چک می‌کنه.",
    "The one your provider gave you.": "همونی که بهت دادن.",
    "The password the server checks. It is stored on this computer and never "
    "shown again.":
        "رمزی که سرور چک می‌کنه. روی همین کامپیوتر ذخیره می‌شه و دیگه نشون داده "
        "نمی‌شه.",
    "Leave it empty if your provider's file carries no password.":
        "اگه این تونل رمز نداره خالی بذارش.",
    "Login": "ورود",
    "{key} — {why}": "{key} — {why}",
    "This file would carry everything. Only the ranges you tick go through it.":
        "این فایل می‌خواد کل اینترنت رو ببره. فقط رنج‌هایی که تیک بزنی ازش رد می‌شن.",
    "Choose a .conf with an [Interface] or a .ovpn.":
        "یه .conf با بخش [Interface] یا یه .ovpn انتخاب کن.",
    "Tick at least one range, or add one.":
        "حداقل یه رنج رو تیک بزن یا یکی اضافه کن.",
    "This tunnel needs a user name and a password.":
        "این تونل نام کاربری و رمز می‌خواد.",
    "{text} is not a range like 10.20.0.0/16.": "«{text}» رنج نیست؛ باید شبیه 10.20.0.0/16 باشه.",
    "Missing file: {name}": "این فایل پیدا نشد: {name}",

    # -- pages/routes_page.py and the sidebar's Routes item -----------------
    "Routes": "مسیرها",
    "Network details": "جزئیات شبکه",
    "Close the line's details": "بستن جزئیات این مسیر",
    "Closes this panel and puts the focus back on the line.":
        "این پنل رو می‌بنده و برمی‌گردی روی همون خط.",
    "Changed your mind? Close it and the map is yours again.":
        "پشیمون شدی؟ ببندش و برگرد به نقشه.",
    "Every line that leaves this computer: your tunnels, the main server, what "
    "goes direct and what is blocked.":
        "همهٔ مسیرهایی که از این کامپیوتر بیرون می‌ره: تونل‌هات، سرور اصلی، چیزایی "
        "که مستقیم می‌رن و چیزایی که بسته‌ان.",
    "Want to know where your traffic goes? Look here first.":
        "می‌خوای بدونی ترافیکت از کجا می‌ره؟ اول این‌جا رو ببین.",

    # -- ui/routes_panel.py: the line's detail panel ------------------------
    "This tunnel is on": "این تونل روشنه",
    "Turns this tunnel's ranges on or off.":
        "رنج‌های این تونل رو روشن یا خاموش می‌کنه.",
    "Off keeps the ranges on the map and carries nothing.":
        "وقتی خاموشه رنج‌هاش روی نقشه می‌مونن ولی چیزی ازش رد نمی‌شه.",
    "No range yet.": "هنوز رنجی نداره.",
    "Another program made this route.": "این مسیر رو یه برنامهٔ دیگه ساخته.",
    "A range, like 10.20.0.0/16": "یه رنج، مثل 10.20.0.0/16",
    "One range that goes through this tunnel. Press Enter or Add.":
        "یه رنج که از این تونل رد بشه. Enter یا «افزودن» رو بزن.",
    "10.20.0.0/16 sends everything on it through the tunnel.":
        "با 10.20.0.0/16 هر چی توی این رنجه از تونل می‌ره.",
    "Remove {range}": "حذف {range}",
    "Removes this range from the tunnel.": "این رنج رو از تونل برمی‌داره.",
    "The range goes back to the main server.":
        "این رنج برمی‌گرده روی سرور اصلی.",
    "This tunnel already has {range}.": "این تونل {range} رو از قبل داره.",
    "Line colour": "رنگ خط",
    "Purple": "بنفش",
    "Pink": "صورتی",
    "Indigo": "نیلی",
    "Orange": "نارنجی",

    # -- ui/pages/routes_page.py and lane_dialog.py: adding a tunnel --------
    "Adds a line to the map: paste a share link, read a QR picture, or open a "
    "WireGuard .conf or an OpenVPN .ovpn.":
        "یه خط به نقشه اضافه می‌کنه: لینک بچسبون، عکس کد QR بده، یا فایل .conf "
        "وایرگارد و .ovpn باز کن.",
    "Your provider sent you a file or a link? Add it here.":
        "فایل یا لینک برات فرستادن؟ همین‌جا اضافه‌ش کن.",
    "WireGuard or OpenVPN file": "فایل WireGuard یا OpenVPN",
    "Opens a WireGuard .conf or an OpenVPN .ovpn, reads it once and asks for "
    "the ranges that go through it.":
        "یه .conf وایرگارد یا .ovpn باز می‌کنه، یه بار می‌خونه و می‌پرسه کدوم رنج‌ها "
        "ازش رد بشن.",
    "Your provider sent you a file? This is the one.":
        "برات فایل فرستادن؟ همین گزینه‌ست.",
    "Reads a share link -- vless://, wireguard:// and the rest -- and adds the "
    "servers it names.":
        "یه لینک اشتراک (vless://، wireguard:// و بقیه) رو می‌خونه و سرورهاش رو "
        "اضافه می‌کنه.",
    "A friend sent you a link in a message? Paste it.":
        "یکی برات لینک فرستاده؟ بچسبونش.",
    "Reads a link out of a picture of a QR code.":
        "لینک رو از روی عکس کد QR می‌خونه.",
    "Use as main server": "استفاده به‌عنوان سرور اصلی",
    "Replaces the main server: the Servers list gets this one, and everything "
    "that is not routed elsewhere uses it.":
        "می‌ره توی فهرست سرورها و سرور اصلی می‌شه؛ هر چی مسیر جدا نداشته باشه از این "
        "رد می‌شه.",
    "Your provider's file is the server you want everywhere?":
        "می‌خوای همهٔ اینترنتت از همین بره؟",
    "Use beside the main server": "استفاده کنار سرور اصلی",
    "Keeps the main server and adds this tunnel beside it: it carries only the "
    "ranges you tick.":
        "سرور اصلی سر جاش می‌مونه و این تونل کنارش اضافه می‌شه؛ فقط رنج‌هایی که تیک "
        "بزنی ازش رد می‌شن.",
    "A second tunnel for one network, next to the main one.":
        "یه تونل دوم برای یه شبکهٔ خاص، کنار تونل اصلی.",

    # -- pages/routes_page.py: the quiet "Reconnect to apply" bar -----------
    "Reconnect to apply": "برای اعمال شدن، دوباره وصل شو",
    "Reconnect": "اتصال دوباره",
    "Changed a tunnel while connected? Press this and it applies in a few "
    "seconds.":
        "وسط اتصال تونلی رو عوض کردی؟ این رو بزن تا چند ثانیه‌ای اعمال بشه.",

    # -- pages/network_page.py: the way back to Routes ----------------------
    "Back to Routes": "بازگشت به مسیرها",
    "Goes back to the Routes page.": "برمی‌گردی به صفحهٔ مسیرها.",
    "Seen enough? Back to your lines.":
        "دیدی؟ برگرد سر مسیرهات.",

    # -- routes_state.py: why a tunnel carries nothing ----------------------
    "The server refused the username or the password.":
        "سرور نام کاربری یا رمز رو قبول نکرد.",
    "No secure connection to the server yet. Trying again.":
        "هنوز اتصال امن با سرور برقرار نشده؛ دوباره دارم امتحان می‌کنم.",
    "OpenVPN is not installed.": "OpenVPN نصب نیست.",
    "The server sent its ranges. Reconnect to use them.":
        "سرور رنج‌هاش رو فرستاد؛ دوباره وصل شو تا ازشون استفاده بشه.",
    "The server sent no ranges. Add the ones you need.":
        "سرور هیچ رنجی نفرستاد؛ رنج‌هایی که لازم داری رو خودت اضافه کن.",
    "The server does not answer. Trying again.":
        "سرور جواب نمی‌ده؛ دوباره دارم امتحان می‌کنم.",
    "It did not start. The Activity page says why.":
        "این تونل شروع نشد؛ دلیلش توی صفحهٔ فعالیته.",

    # -- core/apps.py: why an app cannot be recognised ----------------------
    "Safari's traffic comes from a system process other apps share.":
        "ترافیک Safari از فرایندی می‌آد که بقیهٔ برنامه‌ها هم ازشون استفاده می‌کنن.",
    "This web app's traffic comes from Chrome.":
        "ترافیک این وب‌اپ از Chrome می‌آد.",
    "A Flatpak app starts through a wrapper, so the program that makes the "
    "connection cannot be named.":
        "برنامهٔ Flatpak از راه یک لایهٔ میانی شروع می‌شه، برای همین نمی‌شه گفت "
        "کدوم برنامه اتصال رو برقرار می‌کنه.",
    "A Snap app starts through a wrapper, so the program that makes the "
    "connection cannot be named.":
        "برنامهٔ Snap از راه یک لایهٔ میانی شروع می‌شه، برای همین نمی‌شه گفت "
        "کدوم برنامه اتصال رو برقرار می‌کنه.",
    "This app starts through a script, so its traffic cannot be told apart.":
        "این برنامه با یک اسکریپت شروع می‌شه، برای همین نمی‌شه ترافیکش رو "
        "جدا شناخت.",
    # -- ui/places_dialog.py: where are you, and the saved places ----------
    "New network": "شبکهٔ جدید",
    "You are on a new network. Where are you?":
        "روی شبکهٔ جدیدی هستی. کجایی؟",
    "Home": "خانه",
    "Work": "کار",
    "Cafe or other public place": "کافه یا جای عمومی",
    "Not now": "بعداً",
    "Nothing changes: your own settings stay as they are.":
        "چیزی عوض نمی‌شه؛ تنظیمات خودت همون می‌مونه.",
    "Connects by itself, and blocks the internet if the tunnel drops.":
        "خودش وصل می‌شه و اگه تونل قطع بشه، اینترنت رو می‌بنده.",
    "You can change it later on the Places page.":
        "بعداً می‌تونی توی صفحهٔ مکان‌ها عوضش کنی.",
    "Skips this network: sushTun will not ask about it again.":
        "این شبکه را رد می‌کنه؛ ساش‌تان دیگه نمی‌پرسه.",
    "Change your mind later on the Places page.":
        "بعداً نظرت رو توی صفحهٔ مکان‌ها عوض کن.",
    "Places": "مکان‌ها",
    "What should happen on each network you use.":
        "روی هر شبکه‌ای که استفاده می‌کنی چه اتفاقی بیفته.",
    "Add where I am now": "همین‌جایی که هستم رو اضافه کن",
    "Remembers the network you are on right now as a place.":
        "شبکه‌ای که همین حالا روی آنی رو به‌عنوان یک مکان به یاد می‌سپاره.",
    "Sit down at a new Wi-Fi and press this once.":
        "پشت یک وای‌فای جدید بنشین و یک بار این رو بزن.",
    "Place name": "نام مکان",
    "How this place is named in your list. Just for you.":
        "این مکان توی فهرستت چطور نامیده بشه. فقط برای خودت.",
    "\"Home\" and \"Office\" are easier to find than a network name.":
        "«خانه» و «دفتر» پیدا کردنشون از نام شبکه راحت‌تره.",
    "My usual server": "سرور همیشگی من",
    "(server no longer there)": "(سرور دیگه آنجا نیست)",
    "The server this place uses. Leave it on your usual server to keep whatever "
    "you pick yourself.":
        "سروری که این مکان ازش استفاده می‌کنه. روی سرور همیشگی خودت بذار تا هر "
        "چیزی که خودت انتخاب می‌کنی حفظ بشه.",
    "A slower server at home, a faster one at work?":
        "سرور کندتر توی خانه و سریع‌تر توی محل کار؟",
    "Choose another server": "انتخاب سرور دیگر",
    "The server this place used is gone. Pick another one.":
        "سروری که این مکان ازش استفاده می‌کرد رفته. یکی دیگه انتخاب کن.",
    "Deleted a server? Its place still needs one.":
        "سروری رو پاک کردی؟ مکان اون هنوز به یکی نیاز داره.",
    "Connect by itself here": "اینجا خودش وصل شه",
    "Connects as soon as this network appears.":
        "به‌محض این‌که این شبکه پیدا شد وصل می‌شه.",
    "Handy at home: no button to press.":
        "توی خانه کاربردی‌ه: دکمه‌ای نیست که بفشاری.",
    "Block the internet if the tunnel drops": "اگه تونل قطع شد، اینترنت بسته شه",
    "Nothing leaves this computer except through the tunnel.":
        "هیچ‌چیز بیرون از تونل از این کامپیوتر رد نمی‌شه.",
    "A dropped tunnel must not show your real address.":
        "تونلی که قطع شده نباید آدرس واقعی‌ات رو نشون بده.",
    "Put the firewall on here": "اینجا فایروال روشن باشه",
    "The system itself drops anything that is not on the tunnel.":
        "خود سیستم هر چیزی رو که توی تونل نباشه می‌بنده.",
    "The strongest guard against a leak.": "قوی‌ترین نگهبان در برابر نشتی.",
    "Forget": "حذف این مکان",
    "Removes this place. The network becomes new again.":
        "این مکان رو برمی‌داره. شبکه دوباره جدید می‌شه.",
    "Moving router? Forget the old place and add the new one.":
        "روتر رو عوض کردی؟ مکان قدیمی رو فراموش کن و جدید رو اضافه کن.",
    "Already on in Settings.": "توی تنظیمات همین حالا روشنِه.",
    "No places yet.\n\nA place remembers one network and what should happen "
    "there: which server to use, and whether to connect by itself.":
        "هنوز مکانی نیست.\n\nهر مکان یک شبکه رو به یاد می‌سپاره و می‌دونه اونجا "
        "چه اتفاقی بیفته: از کدوم سرور استفاده بشه، و خودش وصل بشه یا نه.",
    # -- ui/doctor_dialog.py: the three questions and the answer -----------
    "Why is nothing working?": "چرا هیچی کار نمی‌کنه؟",
    "What is wrong?": "مشکل چیه؟",
    "Nothing opens": "هیچی باز نمی‌شه",
    "Checks the network, the tunnel and your server, one by one, "
    "and says where it stops.":
        "شبکه، تونل و سرورت رو یکی‌یکی بررسی می‌کنه و می‌گه کجا گیر کرده.",
    "Open this when a page you know works stays empty.":
        "وقتی صفحه‌ای که همیشه باز می‌شد خالی موند، این رو بزن.",
    "One site does not open": "یه سایت باز نمی‌شه",
    "Checks that one site, and whether your routing sends it "
    "somewhere it should not.":
        "همون سایت رو بررسی می‌کنه و می‌بینه مسیریابی جای اشتباهی نفرستدش.",
    "Name the site that stays empty; the rest are not asked about.":
        "آدرس سایتی که باز نمی‌شه رو بنویس؛ سراغ بقیه نمی‌ریم.",
    "It is slow": "کنده",
    "Runs the speed test on your servers, so you can see which "
    "one is quick right now.":
        "تست سرعت رو روی سرورهات اجرا می‌کنه تا ببینی الان کدوم سریع‌تره.",
    "Use this when pages open but take their time.":
        "وقتی صفحه‌ها باز می‌شن ولی طول می‌کشه، این رو بزن.",
    "Which site?": "کدوم سایت؟",
    "The address of the site that does not open. A pasted "
    "link keeps its address.":
        "آدرس سایتی که باز نمی‌شه. از لینکی که بچسبونی فقط آدرس سایت برداشته می‌شه.",
    "Paste the whole link; the rest of it is dropped.":
        "کل لینک رو بچسبون؛ بقیه‌ش کنار گذاشته می‌شه.",
    "The site to check. Leave it empty to check the whole "
    "connection instead.":
        "سایتی که باید بررسی بشه. خالی بذاری، کل اتصال بررسی می‌شه.",
    "Type the address exactly as you type it in the browser.":
        "آدرس رو همون‌طور که توی مرورگر می‌نویسی بنویس.",
    "Check this site": "این سایت رو بررسی کن",
    "Could not check. Try again.": "بررسی نشد. دوباره امتحان کن.",
    "This computer is not connected to any network. "
    "Check the Wi-Fi or the cable.":
        "این کامپیوتر به هیچ شبکه‌ای وصل نیست. وای‌فای یا کابل رو نگاه کن.",
    "The kill switch is blocking the internet with no tunnel up.":
        "تونلی روشن نیست و کیل‌سوئیچ اینترنت رو بسته.",
    "sushTun is not connected.": "sushTun وصل نیست.",
    "The tunnel stopped running.": "تونل از کار افتاده.",
    "Your subscription has expired or its data is used up.":
        "اشتراکت تموم شده؛ یا وقتش یا حجمش.",
    "Your clock is wrong, so secure connections fail. "
    "Set the date and time, then try again.":
        "ساعت کامپیوترت اشتباهه و اتصال‌های امن خطا می‌دن. "
        "تاریخ و ساعت رو درست کن و دوباره امتحان کن.",
    "Your server does not answer, but the internet does.":
        "اینترنت وصله ولی سرورت جواب نمی‌ده.",
    "Your network has no internet right now. "
    "Check your router or your internet provider.":
        "شبکه‌ت الان اینترنت نداره. مودم یا سرویس اینترنتت رو بررسی کن.",
    "Neither your server nor the internet answered.":
        "نه سرورت جواب داد، نه اینترنت.",
    "Your server answers, but the tunnel carries nothing.":
        "سرورت جواب می‌ده ولی چیزی از تونل رد نمی‌شه.",
    "Site names cannot be looked up right now.":
        "الان آدرس سایت‌ها پیدا نمی‌شه (مشکل از DNS).",
    "Your own routing rules block that site.":
        "قانون‌های مسیریابی خودت این سایت رو بستن.",
    "That site is set to go direct, without the tunnel.":
        "این سایت روی «مستقیم» تنظیم شده و از تونل رد نمی‌شه.",
    "That site refuses this server; another one may open it.":
        "این سایت این سرور رو قبول نمی‌کنه؛ شاید با یه سرور دیگه باز بشه.",
    "That site opens and everything else is fine.":
        "این سایت باز می‌شه و بقیه چیزها هم درسته.",
    "Everything measured is fine.": "هر چی بررسی شد درست بود.",
    "I could not check everything, so I can't say what is wrong. "
    "Try again in a moment.":
        "نتونستم همه‌چیز رو بررسی کنم، برای همین معلوم نیست مشکل کجاست. "
        "یه کم دیگه دوباره امتحان کن.",
    "Something is wrong; here is what to do about it.":
        "یه چیزی درست نیست؛ این کار رو می‌تونی بکنی.",
    "Try another server": "یه سرور دیگه امتحان کن",
    "Open subscriptions": "باز کردن اشتراک‌ها",
    "Open routes": "باز کردن مسیرها",
    "Send it through the tunnel": "از تونل ردش کن",
    "Run the speed test": "تست سرعت بگیر",
    "Your network": "شبکه‌ت",
    "The kill switch": "کیل‌سوئیچ",
    "The tunnel process": "برنامه‌ی تونل",
    "Your subscription": "مدت اشتراک",
    "Your data": "حجم اشتراک",
    "Your clock": "ساعت کامپیوتر",
    "Your server": "سرورت",
    "Your internet": "اینترنتت",
    "The tunnel": "تونل",
    "Your DNS": "پیدا کردن آدرس‌ها (DNS)",
    "Where that site goes": "مسیر این سایت",
    "That site": "خود سایت",
    # -- tickets.py: the row of site tickets --------------------------------
    "Previous tickets": "بلیت‌های قبلی",
    "Next tickets": "بلیت‌های بعدی",
    "Add site": "آدرس سایت",
    "example.com or a full link": "example.com یا یه لینک کامل",
    "A site address": "آدرس سایت",
    "Drag to a line or click a site, then a line.":
        "بلیت رو بکش روی یه خط، یا اول روی بلیت بزن بعد روی خط.",
    "Type a site address, then press Enter.":
        "آدرس سایت رو بنویس و Enter بزن.",
    "That is not a site address.":
        "این آدرس سایت نیست.",
    "{group} ticket": "بلیت {group}",
    "{site} ticket": "بلیت {site}",

    # -- route_drag.py: the rules of one ticket on one line -----------------
    "This line is only for networks.": "این خط فقط برای شبکه‌هاست.",
    "It is already here.": "همین‌جاست.",
    "It is in your blocked list. Remove it there first.":
        "توی لیست مسدودهاته. اول از اونجا برش دار.",
    "Strict mode keeps these on your main server.":
        "حالت سخت‌گیرانه این‌ها رو روی سرور اصلی نگه می‌داره.",
    "{name} goes through the main server.":
        "{name} از سرور اصلی رد می‌شه.",
    "{name} will not open at all.": "{name} دیگه اصلاً باز نمی‌شه.",
    "{name} goes through {server}.": "{name} از {server} رد می‌شه.",

    # -- pages/routes_page.py + main_window.py: the drop's receipt ---------
    "Pick a line for it.": "یه خط براش انتخاب کن.",
    "Block it": "مسدودش کن",
    "Choose another of your servers.": "یکی دیگه از سرورهات رو انتخاب کن.",
    "{name} follows the main server again.": "{name} دوباره از سرور اصلی می\u200cره.",
    "{name} opens without the VPN.": "{name} بدون VPN باز می\u200cشه.",
    "{name} is blocked.": "{name} مسدود شد.",
    "{name} will open without the VPN.": "{name} از این به بعد بدون VPN باز می\u200cشه.",
    "{name} is saved for {server}.": "{name} برای {server} ذخیره شد.",
    "You have no other server.": "سرور دیگه\u200cای نداری.",
    "It takes effect after a reconnect.": "با اتصال دوباره اعمال می\u200cشه.",
    "It applies the next time you connect.": "دفعه\u200cی بعد که وصل شی اعمال می\u200cشه.",
    "It is active now.": "الان فعاله.",
    "Put back.": "برگشت سر جاش.",
    "Your sites were changed since then, so nothing was put back.": "بعد از اون سایت\u200cها رو عوض کردی، برای همین چیزی برنگشت.",
    "Undo": "برگردون",
    "Puts the site back where it was before this drop.":
        "سایت رو برمی‌گردونه جای قبلیش.",
    "Dropped a site on the wrong line? Undo and drop it again.":
        "روی خط اشتباه انداختیش؟ برگردون و دوباره بکش.",
    "Grab a ticket and drag it onto a line.":
        "یه بلیت رو بگیر و بکش روی یه خط.",
    "This server no longer exists.": "این سرور دیگه وجود نداره.",
    "Another server...": "یه سرور دیگه...",

    # -- the automatic line -------------------------------------------------
    "Always the best server": "همیشه بهترین سرور",
    "Now on {server}": "الان روی {server}",
    "Picks when you connect": "وقتی وصل شی انتخاب می‌کنه",
    "Test my servers": "سرورهام رو تست کن",
    "Test your servers first: this needs two that answer.":
        "اول سرورهات رو تست کن: دست‌کم دو تا باید جواب بدن.",
    "{name} always goes through the best server.":
        "{name} همیشه از بهترین سرور رد می‌شه.",
    "{name} is on the automatic line.": "{name} رفت روی خط خودکار.",
    "Testing your servers…": "دارم سرورهات رو تست می‌کنم…",
    "Picked a server for you.": "یه سرور برات انتخاب شد.",
    "Your server stopped answering, so sushTun moved to another one.":
        "سرورت دیگه جواب نمی‌داد، sushTun رفت سراغ یکی دیگه.",
    "Another server has been clearly faster for a while, so sushTun moved to it.":
        "یه سرور دیگه مدتیه خیلی سریع‌تره، sushTun رفت سراغ اون.",
    "None of your servers is answering. sushTun stays put and keeps trying.":
        "هیچ‌کدوم از سرورهات جواب نمی‌دن. sushTun همین‌جا می‌مونه و دوباره امتحان می‌کنه.",
    # -- speed_dialog.py --------------------------------------------------
    "Why am I slow?": "چرا سرعتم کمه؟",
    "Start": "شروع",
    "Measuring your speed through {server} takes about 20 seconds and uses up to {mb} MB.":
        "اندازه گرفتن سرعتت از طریق {server} حدود 20 ثانیه طول می‌کشه و حداکثر {mb} مگابایت مصرف می‌کنه.",
    "You are not connected, so this measures your plain internet without the tunnel; it takes about 20 seconds and uses up to {mb} MB.":
        "وصل نیستی، پس اینترنت خودت رو بدون تونل اندازه می‌گیره؛ حدود 20 ثانیه طول می‌کشه و حداکثر {mb} مگابایت مصرف می‌کنه.",
    "One download alone": "یه دانلود تنها",
    "{n} downloads at once": "{n} دانلود هم‌زمان",
    "Measuring…": "دارم اندازه می‌گیرم…",
    "Your internet is fine: it reaches {best}. But something between you and this server "
    "holds every single download to about {one}.":
        "اینترنتت خوبه و تا {best} می‌رسه. ولی یه چیزی بین تو و این سرور، هر دانلود تکی رو "
        "روی حدود {one} نگه می‌داره.",
    "Your internet reaches {best}, but every single download is held to about {one}.":
        "اینترنتت تا {best} می‌رسه، ولی هر دانلود تکی روی حدود {one} می‌مونه.",
    "What helps: another server. For big files, a download manager that uses several "
    "connections.":
        "چی کمک می‌کنه: یه سرور دیگه. برای فایل‌های بزرگ هم یه دانلود منیجر که با چند "
        "اتصال دانلود کنه.",
    "Fix it": "درستش کن",
    "Test my other servers": "بقیه‌ی سرورهام رو تست کن",
    "This was your plain internet, without the tunnel.":
        "این اینترنت خودت بود، بدون تونل.",
    "This server or your internet gives no more than {speed} right now.":
        "این سرور یا اینترنتت الان بیشتر از {speed} نمی‌ده.",
    "Your internet gives no more than {speed} right now, measured without the tunnel.":
        "اینترنتت الان بیشتر از {speed} نمی‌ده (بدون تونل اندازه گرفته شد).",
    "The test file did not open, so nothing could be measured. If pages open for you, "
    "try again in a minute.":
        "فایل تست باز نشد، برای همین چیزی اندازه‌گیری نشد. اگه سایت‌ها برات باز می‌شن، "
        "یه دقیقه دیگه دوباره امتحان کن.",
    "One download gets {one}, many together get {many}. More at once helps a little; "
    "the rest is the limit of this server or your internet.":
        "یه دانلود تنها {one} می‌گیره و چند تا با هم {many}. چند تا با هم یه کم بهتره؛ "
        "بقیه‌ش سقف همین سرور یا اینترنتته.",
    "I could not tell what is slowing you down.":
        "نتونستم بفهمم چی سرعتت رو کم کرده.",
    "The setting could not be changed.": "تنظیم عوض نشد.",

    # -- apps on a line -----------------------------------------------------
    "Sites":
        "سایت\u200cها",
    "Apps":
        "برنامه\u200cها",
    "Search your apps":
        "تو برنامه\u200cهات بگرد",
    "Look for apps again":
        "دوباره دنبال برنامه\u200cها بگرد",
    "Looking for your apps…":
        "دارم برنامه\u200cهات رو پیدا می\u200cکنم…",
    "Drag to a line or click an app, then a line.":
        "بکش روی یه خط، یا اول روی برنامه کلیک کن و بعد روی خط.",
    "No app by that name.":
        "برنامه\u200cای با این اسم نیست.",
    "No apps found. Press refresh to look again.":
        "برنامه\u200cای پیدا نشد. دکمهٔ تازه\u200cسازی رو بزن تا دوباره بگرده.",
    "Apps cannot be told apart on this connection, so they follow your other rules.":
        "روی این اتصال نمی\u200cشه برنامه\u200cها رو از هم تشخیص داد، پس مثل بقیهٔ ترافیک می\u200cرن.",
    "{app} ticket":
        "بلیت {app}",
    "{name} gets no internet at all.":
        "{name} دیگه هیچ اینترنتی نداره.",
    "{name} connects without the VPN.":
        "{name} بدون VPN وصل می\u200cشه.",
    "{name} will connect without the VPN.":
        "{name} از این به بعد بدون VPN وصل می\u200cشه.",
    "Move":
        "جابه\u200cجا کن",
    "Apps on this line": "برنامه\u200cهای این خط",
    "Fix it for me":
        "برام درستش کن",
    "Checks what is wrong and offers one button that fixes it.":
        "می‌گرده ببینه مشکل کجاست و یه دکمه می‌ده که درستش کنه.",
    "Pages stay empty? Press this first.":
        "صفحه‌ها باز نمی‌شن؟ اول اینو بزن.",
    "Measures your speed and says in one sentence what to do about it.":
        "سرعتت رو اندازه می‌گیره و تو یه جمله می‌گه چی کار کنی.",
    "Videos keep buffering? Start here.":
        "ویدیوها هی گیر می‌کنن؟ از اینجا شروع کن.",
    "“Fix it” lets this server use {n} connections at once. sushTun reconnects by itself.":
        "«درستش کن» اجازه می‌ده این سرور {n} اتصال هم‌زمان داشته باشه. برنامه خودش دوباره وصل می‌شه.",
    "Changed. Reconnecting so it takes effect.":
        "عوض شد. دارم دوباره وصل می‌شم تا اعمال شه.",
    "Use places":
        "از مکان‌ها استفاده کن",
    "sushTun notices which network you are on and does what you chose for it. Off: it never looks.":
        "برنامه می‌فهمه رو کدوم شبکه‌ای و همون کاری رو می‌کنه که براش انتخاب کردی. خاموش باشه، اصلاً نگاه نمی‌کنه.",
    "A cafe connects by itself, home stays as it is.":
        "تو کافه خودش وصل می‌شه، خونه همون‌طور می‌مونه.",
    "I can't recognise this network, so it can't be saved.":
        "این شبکه رو نمی‌تونم بشناسم، برای همین نمی‌شه ذخیره‌ش کرد.",
    "This network is already in your list.":
        "این شبکه همین الان تو فهرستته.",
    "Wait for the speed measurement to finish.":
        "صبر کن اندازه‌گیری سرعت تموم شه.",
    "You have no other server. Add one first.":
        "سرور دیگه‌ای نداری. اول یکی اضافه کن.",
    "Add a server":
        "سرور اضافه کن",
    "Testing your other servers…":
        "دارم بقیه‌ی سرورهات رو تست می‌کنم…",
    "None of your other servers answered.":
        "هیچ‌کدوم از سرورهای دیگه‌ت جواب ندادن.",
    "Check again":
        "دوباره بررسی کن",
    "{name} answers fastest ({ms}).":
        "\u200f{name} از همه زودتر جواب می‌ده ({ms}).",
    "Switch to {name}":
        "برو رو {name}",
    "{place}: connecting to {name}.":
        "\u200f{place}: دارم به {name} وصل می‌شم.",
    "{place}: the kill switch and the firewall are on here":
        "\u200f{place}: اینجا کیل‌سوئیچ و فایروال روشنن",
    "{place}: the kill switch is on here":
        "\u200f{place}: اینجا کیل‌سوئیچ روشنه",
    "{place}: the firewall is on here":
        "\u200f{place}: اینجا فایروال روشنه",
    "{place}: connects by itself here":
        "\u200f{place}: اینجا خودش وصل می‌شه",
    "Click to say where you are.":
        "کلیک کن و بگو کجایی.",
    "Cafe":
        "کافه",
    "Cloudflare refused the request (HTTP {status}).":
        "کلودفلر درخواست رو رد کرد (HTTP {status}).",
    "Cloudflare sent an answer sushTun did not expect.":
        "کلودفلر جوابی داد که برنامه انتظارش رو نداشت.",
    "Xray could not make the keys.":
        "Xray نتونست کلیدها رو بسازه.",
    "Cloudflare could not be reached. Connect to your server first, then press WARP again.":
        "به کلودفلر نرسیدیم. اول به سرورت وصل شو، بعد دوباره WARP رو بزن.",
    "WARP needs a server to go through. Pick a server, or turn WARP off.":
        "\u200fWARP باید از یه سرور رد بشه. یه سرور انتخاب کن یا WARP رو خاموش کن.",
    "The config template already uses a tag that starts with warp-.":
        "قالب کانفیگ از قبل تگی داره که با warp- شروع می‌شه.",
    "WARP does not work with Multiplexing. Turn one of them off.":
        "\u200fWARP با Multiplexing کار نمی‌کنه. یکیشون رو خاموش کن.",
    "WARP does not work with this server, because it has no encryption of its own. "
    "Pick another server, or turn WARP off.":
        "\u200fWARP با این سرور کار نمی‌کنه، چون خود سرور رمزنگاری نداره. یه سرور دیگه انتخاب کن "
        "یا WARP رو خاموش کن.",
    "WARP is on but its account is missing. Turn WARP off and on again.":
        "\u200fWARP روشنه ولی اکانتش نیست. یه بار خاموش و روشنش کن.",
    "Adds Cloudflare after your server: you, then your server, then Cloudflare, then the site. "
    "Sites see a Cloudflare address instead of your server's.":
        "کلودفلر رو بعد از سرورت اضافه می‌کنه: تو، بعد سرورت، بعد کلودفلر، بعد سایت. "
        "سایت‌ها به‌جای آدرس سرورت، آدرس کلودفلر رو می‌بینن.",
    "A site blocks your server or keeps asking if you are a robot? Turn this on.":
        "سایتی سرورت رو بسته یا هی می‌پرسه رباتی؟ این رو روشن کن.",
    "sushTun makes a free, anonymous WARP account for this computer. You type nothing in.\n\n"
    "• Sites will see a Cloudflare address instead of your server's.\n"
    "• Cloudflare then carries your traffic, and its WARP terms apply:\n"
    "  cloudflare.com/application/terms":
        "برنامه یه اکانت WARP رایگان و ناشناس برای این کامپیوتر می‌سازه. لازم نیست چیزی وارد کنی.\n\n"
        "• سایت‌ها به‌جای آدرس سرورت، آدرس کلودفلر رو می‌بینن.\n"
        "• ترافیکت از کلودفلر رد می‌شه و شرایط WARP خودش رو داره:\n"
        "  cloudflare.com/application/terms",
    "Agree and turn on": "قبوله، روشن کن",
    "WARP could not be turned on.": "\u200fWARP روشن نشد.",
    "WARP turned on": "\u200fWARP روشن شد",
    "WARP turned off": "\u200fWARP خاموش شد",
    "WARP is not answering. Turn it off and reconnect.":
        "\u200fWARP جواب نمی‌ده. خاموشش کن و دوباره وصل شو.",
    "WARP": "WARP",
    "WARP: sites see a Cloudflare address, not your server's.":
        "\u200fWARP: سایت‌ها آدرس کلودفلر رو می‌بینن، نه آدرس سرورت رو.",
}
