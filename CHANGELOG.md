# Changelog

## v0.18.6

### Fixed
- **Reconnect could leave you disconnected.** With Serverless or WARP switched on for a server that cannot do it, "Reconnect now" first ended the working connection and only then said why it could not connect. It now checks first and keeps you connected.
- **Mac: the password-free start.** The app it opened could not find the system's network commands, so it could not connect, and it did not know whose clipboard, browser and files to use. After an app update it went back to asking for the password without a word; now it offers to update the helper.
- **Mac: the keyboard language could not be switched inside sushTun.** The app runs with administrator rights, and macOS offered it the administrator's languages, not yours. It now uses yours. A language you add while sushTun is open appears after you open it again.
- **Mac: opening Settings could freeze the window for about 5 seconds**, and Security said IPv6 was not covered while the kill switch did cover it. The same mistaken DNS question as in 0.18.4, in another place.
- **Editing a server could break it.** Opening and saving a server with a cipher or transport the list does not know silently changed it.
- **Mac:** a window hidden with Cmd+H did not come back from the Dock, and long fields such as an address, a UUID or a key were cut off.
- **Windows:** every Connect was about 3 seconds slower since 0.18.2, even with the AI lock off. Opening sushTun a second time could show nothing. Persian names of network cards, programs and folders came out as question marks. Win+arrows and dragging to a screen edge did not snap the window, and the selected server was drawn in broken pieces.
- **Sites on a line:** a Persian domain, an IP address, or an address with a port (example.com:443) had no effect. They work now.
- Wrong entries are no longer accepted or dropped in silence: a port or address that can never work, lines in Routing that are not addresses, anti-filter values, and tunnel files that cannot be used. sushTun says what is wrong.
- Smaller ones: the site field on Routes was too narrow to read, "0 B left" for a subscription without a quota, a chain without a name, and hotspot hints on a Mac, which has none.

### Notes
- Every page and nearly every setting of the Mac version was gone through in a separate window with made-up servers, in English and Persian.
- The password-free start was used on a real Mac: it opened without a password and connected.
- On a real Windows PC the window was gone through the same way. The real tunnel and Setup were not tested there.
- On a Linux virtual machine the real tunnel was run: sites and apps on their lines, the Automatic line, 8 reconnects and a killed Xray with the kill switch on, and the AI lock. Every page was opened by mouse; the packages were not installed by hand.
- The reconnect fix was checked in the installed app on a Mac: with Serverless on for a server that cannot do it, the connection stayed up.
- Typing in two languages was checked in the installed app on a Mac. Keyboards that are input methods, such as Chinese or Japanese, are not covered.

<!-- fa -->

### چی درست شده
- **اتصال دوباره ممکن بود قطعت کنه.** اگه سرورلس یا WARP رو برای سروری روشن می‌کردی که باهاش کار نمی‌کنه، دکمه‌ی اتصال دوباره اول اتصال سالمت رو می‌بست و بعد می‌گفت چرا نمی‌تونه وصل بشه. حالا اول چک می‌کنه و وصل می‌مونی.
- **مک: شروع بدون رمز.** برنامه‌ای که این‌طوری باز می‌شد دستورهای شبکه‌ی سیستم رو پیدا نمی‌کرد و نمی‌تونست وصل بشه. نمی‌دونست با کلیپ‌بورد، مرورگر و فایل‌های کدوم کاربر کار کنه. بعد از به‌روزرسانی هم بی‌صدا دوباره رمز می‌خواست؛ حالا پیشنهاد می‌ده که به‌روز بشه.
- **مک: زبان کیبورد توی خود برنامه عوض نمی‌شد.** برنامه با دسترسی مدیر سیستم اجرا می‌شه و مک زبان‌های اون رو بهش می‌داد، نه زبان‌های تو رو. حالا زبان‌های خودت رو داره. اگه وقتی برنامه بازه زبان جدیدی اضافه کنی، بعد از دوباره باز کردنش دیده می‌شه.
- **مک: باز کردن تنظیمات ممکن بود پنجره رو حدود ۵ ثانیه یخ بزنه**، و بخش امنیت می‌گفت IPv6 پوشش داده نشده، در حالی که kill switch پوششش داده بود. همون پرسش اشتباه DNS که توی 0.18.4 بود، یه جای دیگه.
- **ویرایش سرور ممکن بود خرابش کنه.** اگه رمزنگاری یا نوع انتقال سرور توی لیست نبود، باز کردن و ذخیره کردنش بی‌صدا عوضش می‌کرد.
- **مک:** پنجره‌ای که با Cmd+H مخفی می‌شد از Dock برنمی‌گشت، و فیلدهای بلند مثل آدرس، UUID و کلید نصفه دیده می‌شدن.
- **ویندوز:** از 0.18.2 هر اتصال حدود ۳ ثانیه کندتر شده بود، حتی با قفل AI خاموش. باز کردن دوباره‌ی برنامه ممکن بود هیچی نشون نده. اسم‌های فارسی کارت شبکه، برنامه‌ها و پوشه‌ها علامت سؤال می‌شدن. پنجره با Win+فلش و کشیدن به لبه‌ی صفحه نمی‌چسبید و سرور انتخاب‌شده تیکه‌تیکه دیده می‌شد.
- **سایت‌ها روی خط:** دامنه‌ی فارسی، آدرس IP یا آدرس با پورت (example.com:443) اثری نداشت. حالا کار می‌کنن.
- چیزهای اشتباه دیگه بی‌صدا قبول یا حذف نمی‌شن: پورت یا آدرسی که هیچ‌وقت کار نمی‌کنه، خط‌هایی توی مسیریابی که آدرس نیستن، مقدارهای ضدفیلتر و فایل تونلی که قابل استفاده نیست. برنامه می‌گه مشکل چیه.
- ریزترها: فیلد سایت توی صفحه‌ی مسیرها اون‌قدر باریک بود که خونده نمی‌شد، «۰ بایت مونده» برای اشتراک بدون سقف، زنجیره‌ی بی‌اسم، و راهنمای هات‌اسپات روی مک که اصلاً نداره.

### نکته‌ها
- همه‌ی صفحه‌ها و تقریباً همه‌ی تنظیمات نسخه‌ی مک توی یه پنجره‌ی جدا با سرورهای ساختگی، فارسی و انگلیسی، بررسی شدن.
- شروع بدون رمز روی یه مک واقعی استفاده شد: بدون رمز باز شد و وصل شد.
- روی یه ویندوز واقعی هم پنجره‌ی برنامه همین‌طوری بررسی شد. تونل واقعی و نصب‌کننده اون‌جا تست نشدن.
- روی یه ماشین مجازی لینوکس تونل واقعی اجرا شد: سایت‌ها و برنامه‌ها روی خط خودشون، خط خودکار، ۸ بار اتصال دوباره و کشته شدن Xray با kill switch روشن، و قفل AI. همه‌ی صفحه‌ها با موس باز شدن؛ بسته‌های نصب دستی نصب نشدن.
- اصلاح اتصال دوباره توی برنامه‌ی نصب‌شده روی مک چک شد: سرورلس برای سروری روشن بود که باهاش کار نمی‌کنه و اتصال وصل موند.
- نوشتن به دو زبان توی برنامه‌ی نصب‌شده روی مک چک شد. زبان‌هایی مثل چینی و ژاپنی که روش ورودی جدا دارن رو شامل نمی‌شه.

## v0.18.5

### Fixed
- **Mac: the kill switch could drop during a reconnect.** While sushTun rebuilt the tunnel, it also cleared routes that very old versions used. macOS removed the kill switch's own routes with them, so for a moment traffic could leave with your real IP. They now stay until the new tunnel is up. If the OS firewall was on as well, it was still blocking that traffic.

### Notes
- Only the kill switch on macOS was affected, in earlier versions too. If you use it on a Mac, please update.
- How macOS removes these routes was checked on a real Mac. The fixed reconnect itself was checked there by automated tests only.
- On a Linux virtual machine we watched 8 real reconnects with the kill switch on, and the real address never left.

<!-- fa -->

### چی درست شده
- **مک: kill switch ممکن بود موقع اتصال دوباره برداشته بشه.** وقتی برنامه تونل رو از نو می‌ساخت، مسیرهای نسخه‌های خیلی قدیمی رو هم پاک می‌کرد. مک مسیرهای خود kill switch رو هم با اون‌ها پاک می‌کرد، برای همین ممکن بود یه لحظه ترافیکت با IP واقعیت بیرون بره. حالا تا بالا اومدن تونل جدید سر جاشون می‌مونن. اگه فایروال سیستم هم روشن بوده، جلوی اون ترافیک رو می‌گرفته.

### نکته‌ها
- فقط kill switch روی مک این مشکل رو داشته، نسخه‌های قبلی هم همین‌طور. اگه روی مک ازش استفاده می‌کنی، لطفاً به‌روزرسانی کن.
- اینکه مک این مسیرها رو چطور پاک می‌کنه روی یه مک واقعی چک شده. خود اتصال دوباره‌ی اصلاح‌شده روی مک فقط با تست خودکار چک شده.
- روی یه ماشین مجازی لینوکس ۸ بار اتصال دوباره‌ی واقعی با kill switch روشن رو زیر نظر گرفتیم و آدرس واقعی هیچ‌وقت بیرون نرفت.

## v0.18.4

### Fixed
- **Disconnecting on a Mac takes about 1 second, not 6.** While disconnecting, macOS could look up the name of the tunnel's own network device in DNS, and that DNS had just been switched off with the tunnel. It then waited 5 seconds for an answer. The routes are now taken out first, so nothing is looked up.

### Notes
- Measured in the installed app on one Mac, three times each. Disconnecting took 1.2, 6.1 and 5.8 seconds before and 0.9, 0.7 and 1.2 seconds now. Connecting was not changed on purpose: the tunnel is up in 0.9 to 1.4 seconds.
- Linux and Windows are not changed.

<!-- fa -->

### چی درست شده
- **قطع شدن روی مک حدود ۱ ثانیه طول می‌کشه، نه ۶ ثانیه.** موقع قطع شدن، مک ممکن بود اسم کارت شبکه‌ی خود تونل رو از DNS بپرسه، در حالی که همون DNS با تونل خاموش شده بود. برای همین ۵ ثانیه منتظر جواب می‌موند. حالا اول مسیرها پاک می‌شن و دیگه چیزی پرسیده نمی‌شه.

### نکته‌ها
- توی خود برنامه روی یه مک اندازه گرفته شده، هر کدوم سه بار. قطع شدن قبلاً ۱٫۲، ۶٫۱ و ۵٫۸ ثانیه بود و الان ۰٫۹، ۰٫۷ و ۱٫۲ ثانیه‌ست. وصل شدن رو عمداً عوض نکردیم: تونل بین ۰٫۹ تا ۱٫۴ ثانیه بالا می‌آد.
- لینوکس و ویندوز تغییری نکردن.

## v0.18.3

### Changed
- **Connecting is much faster on Linux.** sushTun used to wait a fixed time for the network card and DNS even when they were ready. It now goes on the moment they are. On a test machine connecting went from 2.1 to 0.35 seconds.
- **Server names are looked up together and only once.** With the firewall or the AI lock on, sites on other servers used to be looked up one after another, and again for each of the two. One slow answer no longer holds up the others, and the lookups cannot take more than 5 seconds at a time.
- The log now says how long each step of connecting and disconnecting took. It holds no address and no server name.

### Notes
- Measured with a real tunnel on a Linux virtual machine, with three extra servers. With DNS made slow on purpose it went from 3.95 to 0.63 seconds. The kill switch, a blocked site and app, and the Automatic line were checked there too.
- On a Mac we saw no clear difference: about 1.4 seconds until the tunnel is up. Disconnecting still takes about 6 seconds there; that is next.
- On Windows it was checked by automated tests only.

<!-- fa -->

### چی عوض شده
- **وصل شدن روی لینوکس خیلی سریع‌تر شد.** قبلاً برنامه یه زمان ثابت برای کارت شبکه و DNS صبر می‌کرد، حتی اگه آماده بودن. حالا همون لحظه که آماده بشن می‌ره جلو. روی دستگاه تست، وصل شدن از ۲٫۱ ثانیه رسید به ۰٫۳۵ ثانیه.
- **آدرس سرورها با هم و فقط یه بار پرسیده می‌شن.** قبلاً وقتی فایروال یا قفل AI روشن بود، آدرس سرورهای جدای سایت‌ها یکی‌یکی پرسیده می‌شد و برای هر کدوم از این دو هم دوباره. حالا یه جواب کند بقیه رو نگه نمی‌داره و هر بار پرسیدن بیشتر از ۵ ثانیه طول نمی‌کشه.
- توی لاگ می‌نویسه هر مرحله‌ی وصل و قطع شدن چقدر طول کشیده. هیچ آدرس یا اسم سروری توش نیست.

### نکته‌ها
- با تونل واقعی روی یه ماشین مجازی لینوکس و سه سرور جدا اندازه گرفته شده. وقتی DNS رو عمداً کند کردیم، از ۳٫۹۵ ثانیه رسید به ۰٫۶۳. همون‌جا kill switch، سایت و برنامه‌ی مسدود و خط خودکار هم چک شدن.
- روی مک فرق مشخصی ندیدیم: حدود ۱٫۴ ثانیه تا بالا اومدن تونل. قطع شدن هنوز اون‌جا حدود ۶ ثانیه طول می‌کشه؛ بعدی همینه.
- روی ویندوز فقط با تست خودکار چک شده.

## v0.18.2

### Fixed
- **The AI lock could keep every AI site blocked while the VPN was connected.** Saving any setting could quietly switch the lock off in the settings while its block stayed in place, and connecting then did not remove it. The same mistake could also leave you without the lock you had turned on. Only the lock's own switch moves it now, and a connected tunnel always removes a leftover block.
- The same block could stay when the firewall rules failed to load, when the start-up job ran after you had connected, or when you turned the lock on after restarting the app over a running tunnel.
- Saving Settings said the OS firewall had changed when it had not.

### Notes
- Checked with the real firewall on a Linux virtual machine: the old version stays blocked, this one opens. On macOS and Windows it was checked by automated tests only.
- If you use the AI lock, open Settings, Security once after updating and check that it is still on.

<!-- fa -->

### چی درست شده
- **قفل AI ممکن بود با این‌که VPN وصله، همه‌ی سایت‌های AI رو بسته نگه داره.** ذخیره‌ی هر تنظیمی می‌تونست بی‌صدا قفل رو توی تنظیمات خاموش کنه، ولی خود بلاک سر جاش می‌موند و وصل شدن هم برش نمی‌داشت. همین اشتباه می‌تونست قفلی رو که روشن کرده بودی هم از کار بندازه. حالا فقط کلید خود قفل عوضش می‌کنه و تونل وصل همیشه بلاک باقی‌مونده رو برمی‌داره.
- همین بلاک ممکن بود وقتی قانون‌های فایروال درست بار نمی‌شدن، وقتی کار شروع سیستم بعد از وصل شدنت اجرا می‌شد، یا وقتی برنامه رو روی یه تونل روشن دوباره باز می‌کردی و قفل رو می‌زدی هم بمونه.
- ذخیره‌ی تنظیمات الکی می‌گفت فایروال سیستم عوض شده.

### نکته‌ها
- با فایروال واقعی روی یه ماشین مجازی لینوکس چک شده: نسخه‌ی قبلی بسته می‌مونه و این یکی باز می‌شه. روی مک و ویندوز فقط با تست خودکار چک شده.
- اگه از قفل AI استفاده می‌کنی، بعد از به‌روزرسانی یه بار تنظیمات، امنیت رو باز کن و ببین هنوز روشنه.

## v0.18.1

### Added
- **WARP behind your server.** Press WARP next to Connect: your traffic goes to your own server, from there to Cloudflare, and then to the site. Sites see a Cloudflare address, not your server's, which helps when a site blocks your server or keeps asking if you are a robot. sushTun makes the free account itself after you agree to Cloudflare's terms.
- WARP works with one server or a chain. Sites and apps you sent Direct, to Blocked or to another server keep their own line.

### Fixed
- Persian notices on the connection card were laid out left to right. They now read the right way.

### Notes
- If WARP dies, traffic waits. It does not fall back to your server's address. sushTun says so after about half a minute, and WARP comes back by itself when it can.
- Press WARP the first time while connected: the account is made through your server.
- WARP does not work with Multiplexing, with Serverless only, or with a server that has no encryption of its own. sushTun says which one it is.
- Checked with a real tunnel on a Linux virtual machine: web, DNS over UDP, a direct and a blocked site, WARP cut off and back, and Xray killed with the kill switch on. Also run in the real app on a Mac: the button, the account, WARP on and off, web and UDP. Not yet run on Windows.
- WARP costs speed, and how much varies. On one connection the installed app gave 12.8 Mbit/s with WARP and 31.6 without it; test runs outside the app gave 21 to 25 against 28.

<!-- fa -->

### چی اضافه شده
- **WARP پشت سرور خودت.** دکمه‌ی WARP رو کنار دکمه‌ی اتصال بزن: ترافیکت می‌ره به سرور خودت، از اونجا به کلودفلر و بعد به سایت. سایت‌ها آدرس کلودفلر رو می‌بینن، نه آدرس سرورت رو. وقتی سایتی سرورت رو بسته یا هی می‌پرسه رباتی، به درد می‌خوره. اکانت رایگانش رو هم بعد از این‌که شرایط کلودفلر رو قبول کردی خود برنامه می‌سازه.
- WARP هم با یه سرور کار می‌کنه هم با زنجیره. سایت‌ها و برنامه‌هایی که گذاشتی روی مستقیم، مسدود یا یه سرور دیگه، روی خط خودشون می‌مونن.

### چی درست شده
- پیام‌های فارسی کارت اتصال از چپ به راست چیده می‌شدن. حالا درست خونده می‌شن.

### نکته‌ها
- اگه WARP قطع بشه، ترافیک صبر می‌کنه و با آدرس سرورت بیرون نمی‌ره. بعد از حدود نیم دقیقه برنامه بهت می‌گه، و هر وقت WARP برگرده خودش دوباره کار می‌کنه.
- بار اول وقتی وصلی WARP رو بزن، چون اکانتش از راه سرورت ساخته می‌شه.
- WARP با Multiplexing، با «فقط سرورلس» و با سروری که خودش رمزنگاری نداره کار نمی‌کنه. برنامه بهت می‌گه مشکل کدومه.
- با تونل واقعی روی یه ماشین مجازی لینوکس تست شده: وب، DNS روی UDP، سایت مستقیم و مسدود، قطع و وصل شدن WARP، و کشته شدن Xray با kill switch روشن. روی مک هم توی خود برنامه اجرا شده: دکمه، ساختن اکانت، روشن و خاموش کردن WARP، وب و UDP. روی ویندوز هنوز اجرا نشده.
- WARP سرعت رو کم می‌کنه و مقدارش ثابت نیست. روی یه اتصال، خود برنامه با WARP حدود ۱۲٫۸ مگابیت داد و بدونش ۳۱٫۶. تست‌های بیرون از برنامه ۲۱ تا ۲۵ در برابر ۲۸ بودن.

## v0.18.0

### Added
- **Put a site or an app on its own line, with the mouse.** On the Routes page, drag YouTube, Telegram, the AI sites or any address onto a line: a server, Direct, or Blocked. A click or the keyboard works too, and Undo takes it back. The new Apps tab does the same for the programs on your computer, for example the bank app directly and Telegram through Paris.
- **The Automatic line.** Sites on it always use the best of your tested servers. When that server dies, or another one is clearly faster for a while, they move by themselves without reconnecting. It moves as rarely as it can, because every move changes your address and some sites then ask you to log in again.
- **"Fix it for me".** One button checks your network, server, tunnel, DNS, clock and subscription, says in plain words what is wrong, and offers one button to fix it. You can also ask why one site does not open.
- **"Why am I slow?"** Measures one, four and sixteen downloads at once. If each connection is slow but many together are fast, one button lets an XHTTP server use more connections. It uses up to 150 MB and starts only when you say so.
- **Live traffic on the map.** Dots move along every line that carries traffic, with its speed under its name.
- **Places** (off by default). sushTun can remember home, work or a cafe, and choose the server, connect by itself or turn on the kill switch there. A place can only add protection, never turn yours off.
- **Number of connections for XHTTP servers**, in the server's own settings.

### Changed
- The live speed is read from Xray directly instead of starting a program for every reading, so it costs far less.

### Fixed
- **Your own routing rules for programs did nothing for up to a minute after connecting** (seen on Linux). They now work from the start.
- Closing Settings or the update window while it was still waiting for an answer could raise a hidden error.

### Notes
- Checked with a real tunnel on a Linux virtual machine, a Mac and a Windows PC: sites and apps on their lines, a blocked app, the Automatic line, and nothing leaving with the real address when Xray dies with the kill switch on. Leaving a dead server, and a place turning the kill switch on, were checked on Linux only.
- The Automatic line checks its servers once a minute, so it needs one to two minutes to notice a dead one.
- Safari, Flatpak and Snap apps cannot be told apart; the app says so. On macOS with the tun2socks fallback app rules are left out.
- The speed check was run in the real app on macOS. The one-click fixes were tested automatically, not on a live connection.
- On the Windows PC, a site or an app on a second server was not checked, because it had no second address to compare with. Dragging and the speed check were tried by hand on the Mac only.
- Windows: if Setup says it could not close sushTun, wait a few seconds and press Retry. 0.17 can need longer than Windows allows to put your network back.

<!-- fa -->

### چی اضافه شده
- **هر سایت یا برنامه رو با موس بذار روی خط خودش.** توی صفحه‌ی مسیرها، یوتیوب، تلگرام، سایت‌های AI یا هر آدرسی رو بکش روی یه خط: یه سرور، مستقیم یا مسدود. با کلیک و کیبورد هم می‌شه و دکمه‌ی برگردوندن هم داره. تب جدید «برنامه‌ها» همین کار رو برای برنامه‌های کامپیوترت می‌کنه، مثلاً برنامه‌ی بانک مستقیم بره و تلگرام از پاریس.
- **خط «خودکار».** سایت‌هایی که روشن همیشه از بهترین سروری که تست کردی رد می‌شن. اگه اون سرور بمیره، یا یکی دیگه یه مدت واضحاً سریع‌تر باشه، خودشون بدون اتصال دوباره جابه‌جا می‌شن. تا جایی که بشه کم جابه‌جا می‌شه، چون هر بار آدرست عوض می‌شه و بعضی سایت‌ها دوباره ازت ورود می‌خوان.
- **«برام درستش کن».** یه دکمه که شبکه، سرور، تونل، DNS، ساعت و اشتراکت رو چک می‌کنه، ساده می‌گه مشکل کجاست و یه دکمه برای درست کردنش می‌ذاره جلوت. می‌تونی بپرسی چرا فلان سایت باز نمی‌شه.
- **«چرا سرعتم کمه؟»** با یک، چهار و شونزده دانلود هم‌زمان سرعتت رو می‌سنجه. اگه هر اتصال تنهایی کند باشه ولی با هم سریع باشن، یه دکمه تعداد اتصال سرور XHTTP رو زیاد می‌کنه. تا ۱۵۰ مگابایت مصرف داره و فقط وقتی خودت بگی شروع می‌شه.
- **ترافیک زنده روی نقشه.** روی هر خطی که ترافیک داره نقطه‌ها حرکت می‌کنن و سرعتش زیر اسمش نوشته می‌شه.
- **مکان‌ها** (پیش‌فرض خاموش). sushTun می‌تونه خونه، محل کار یا کافه رو یادش بمونه و اونجا سرور رو عوض کنه، خودش وصل بشه یا kill switch رو روشن کنه. مکان فقط محافظت اضافه می‌کنه و هیچ‌وقت محافظت خودت رو خاموش نمی‌کنه.
- **تعداد اتصال برای سرورهای XHTTP**، توی تنظیمات خود سرور.

### چی عوض شده
- سرعت لحظه‌ای مستقیم از خود Xray خونده می‌شه و دیگه برای هر بار خوندن یه برنامه‌ی جدا باز نمی‌شه، پس خیلی سبک‌تره.

### چی درست شده
- **قانون‌های مسیریابی خودت برای برنامه‌ها تا یک دقیقه بعد از اتصال کار نمی‌کردن** (روی لینوکس دیده شد). حالا از همون اول کار می‌کنن.
- اگه تنظیمات یا پنجره‌ی به‌روزرسانی رو قبل از رسیدن جواب می‌بستی، ممکن بود یه خطای پنهان پیش بیاد.

### نکته‌ها
- با تونل واقعی روی یه ماشین مجازی لینوکس، روی مک و روی یه ویندوز واقعی تست شده: سایت‌ها و برنامه‌ها روی خط خودشون، برنامه‌ی مسدود، خط خودکار، و این‌که وقتی Xray با kill switch روشن می‌میره چیزی با آدرس واقعیت بیرون نمی‌ره. جابه‌جا شدن از روی سرور خاموش و روشن شدن kill switch با مکان فقط روی لینوکس تست شده.
- خط خودکار هر یک دقیقه سرورهاش رو چک می‌کنه، پس یکی دو دقیقه طول می‌کشه تا بفهمه یکی مرده.
- Safari و برنامه‌های Flatpak و Snap رو نمی‌شه جدا کرد و خود برنامه هم این رو می‌گه. روی مک، وقتی از tun2socks استفاده می‌شه، قانون برنامه‌ها کنار گذاشته می‌شن.
- سنجش سرعت توی خود برنامه روی مک اجرا شده. دکمه‌های درست کردن فقط با تست خودکار چک شدن، نه روی اتصال واقعی.
- روی ویندوز، فرستادن سایت یا برنامه روی سرور دوم چک نشده، چون سرور دومی با آدرس متفاوت نداشت. کشیدن با موس و سنجش سرعت هم فقط روی مک با دست امتحان شدن.
- ویندوز: اگه نصب‌کننده گفت نتونسته sushTun رو ببنده، چند ثانیه صبر کن و Retry بزن. 0.17 گاهی برای برگردوندن شبکه‌ت بیشتر از مهلت ویندوز وقت می‌خواد.

## v0.17.1

### Fixed
- **Linux: with the kill switch on, the internet stayed blocked after the network dropped and came back.** The network returned, but the tunnel could not reach its server until the whole connection was rebuilt. sushTun now puts the lost routes back within 15 seconds (up to a minute while the window is hidden), without showing your real IP.
- **Reconnect is offered whenever the kill switch is holding the internet.** Before, the message told you to reconnect but the button was not there, and Disconnect was the only way out. It goes back to the server that dropped, not to the one you have selected in the list.
- **A manual reconnect that fails keeps trying.** It used to stop there and leave the internet blocked. With "Reconnect by itself when the VPN drops" turned off it does not retry, and the status line now says so honestly.

### Notes
- The network drop was reproduced and the repair checked on a Linux virtual machine with a real tunnel. The Reconnect button and the retry were only tested automatically.
- On Windows and macOS this kind of network drop was not tested. There, the check every 20 seconds rebuilds the connection when no traffic comes back.

<!-- fa -->

### چی درست شده
- **لینوکس: با kill switch روشن، بعد از قطع و وصل شدن شبکه اینترنت بسته می‌موند.** شبکه برمی‌گشت، ولی تونل تا وقتی کل اتصال از نو ساخته نمی‌شد به سرورش نمی‌رسید. حالا sushTun مسیرهای پاک‌شده رو تا ۱۵ ثانیه بعد برمی‌گردونه (وقتی پنجره مخفیه تا یک دقیقه)، بدون این‌که IP واقعیت دیده بشه.
- **هر وقت kill switch اینترنت رو بسته باشه، دکمه‌ی اتصال دوباره هم هست.** قبلاً پیام می‌گفت دوباره وصل شو ولی دکمه‌ای نبود و تنها راه Disconnect بود. این دکمه به همون سروری وصل می‌شه که قطع شده، نه سروری که توی لیست انتخاب کردی.
- **اگه اتصال دوباره‌ی دستی شکست بخوره، برنامه به تلاش ادامه می‌ده.** قبلاً همون‌جا ول می‌کرد و اینترنت بسته می‌موند. اگه «اتصال دوبارهٔ خودکار وقتی VPN قطع می‌شود» رو خاموش کرده باشی دوباره تلاش نمی‌کنه و همین رو درست بهت می‌گه.

### نکته‌ها
- قطع و وصل شدن شبکه و ترمیمش روی یه ماشین مجازی لینوکس با تونل واقعی تست شده. دکمه‌ی اتصال دوباره و تلاش مجدد فقط با تست خودکار چک شدن.
- این نوع قطعی روی ویندوز و مک تست نشده. اونجا چک هر ۲۰ ثانیه، وقتی جوابی از تونل برنگرده، اتصال رو از نو می‌سازه.

## v0.17.0

### Added
- **Other VPNs beside your main server: WireGuard and OpenVPN.** Add a `.conf` or `.ovpn` file and choose which ranges go through it, for example the office network, while everything else keeps using your V2Ray server. It never takes over the internet or another network's routes: a range that is already yours, or already used by another VPN, is shown to you instead of being taken silently. The kill switch, the firewall and AI lock keep working around it.
- **Routes page.** One map of where your traffic goes: the main tunnel, each VPN, what goes direct, what is blocked, local proxies and the hotspot. Click a line to change it. Changes wait for "Reconnect" and never drop your connection by themselves.
- **Network details.** Which network cards and routes this computer has and who owns each one, so you can see what sushTun changes and what it leaves alone. It only reads.
- **More from the right-click menu.** Give a server its own local proxy port, send chosen sites through it, or add it to a chain, all at the same time as the main tunnel. The new "Used for" column shows what each server is doing.
- **Hotspot protection** (Linux). Block ranges, ports or sites for the devices on your hotspot only.
- **The connection heals itself** (Security page, on by default). While connected, sushTun checks every 20 seconds that real traffic comes back through the tunnel. If Xray dies, or three checks in a row fail, it rebuilds the connection to the same server and keeps trying until it works or you press Disconnect.
- **Switch to another server when this one is dead** (off by default). After repeated failures it moves to the fastest other server you have tested. Your exit country may change, so you have to turn it on yourself.
- **IPv6 is blocked while connected** (on by default). The tunnel carries IPv4 only, so on a network with IPv6 your real address could be seen. Turn it off on the Security page if you need IPv6 on your own network.
- Servers that only have an IPv6 address are accepted. They do not work together with the kill switch; sushTun says so instead of failing.

### Fixed
- **The kill switch and the firewall stay up during a reconnect.** They used to be lifted while the old connection closed and the new one opened, so your real IP was visible for that moment, and stayed visible if the new connection failed. Now the internet stays blocked until the tunnel is back or you press Disconnect.
- **Debian 12, Debian 13 and Ubuntu 22.04/24.04: the .deb could not be installed** because it asked for glibc 2.43. It is now built on Ubuntu 22.04, and every release is installed and started on Debian 12, Debian 13 and Ubuntu 22.04 before it is published. The portable Linux build is made the same way.
- **A damaged settings file no longer turns your protection off.** After a crash or a full disk the app used to start with default settings, with the kill switch off. Files are now written atomically, and the previous copy is restored.
- **Your servers and settings are readable only by the app.** On macOS and Linux other users of the same computer could read them. Existing files are fixed on the first start.
- **MASQUE servers did not work in v0.16.** The bundled Xray did not have that transport.
- **Sites set to "direct" were blocked when the firewall was on** (macOS and Linux).
- The macOS helper no longer writes its log to a shared folder.

### Security
- Xray-core is now 26.11.9, which fixes GHSA-5wf9-h793-w73c (high). In 26.3.27 a pinned certificate with no server name could be accepted wrongly; sushTun now always sends a name too.
- New Xray versions refuse VLESS and Trojan without encryption on public addresses. For those servers only, sushTun still runs the older 26.3.27, so they keep working. **They are not encrypted: move to TLS or REALITY if you can.**
- The Xray downloads used for the builds are checked against pinned SHA-256 hashes.

### Notes
- Checked in an isolated Linux network with a real tunnel: during repeated reconnects, with the kill switch or with the firewall on, not one request left with the real address. The IPv6 block and reconnecting a proxy chain were checked the same way.
- WireGuard and OpenVPN beside the main server were checked the same way against real servers: a killed OpenVPN comes back by itself, and when Xray dies or the app is killed nothing leaves with the real address and nothing is left behind.
- OpenVPN itself is not bundled. On Linux the `openvpn` package is used, on Windows OpenVPN's own installer, on macOS only the MacPorts build.
- **Not tested on a real Windows machine:** the new Xray core, the reconnect with the kill switch held, and WireGuard or OpenVPN beside the main server. The Windows builds are made and the automated tests pass.
- Hotspot protection was checked with real nftables rules, not with a real Wi-Fi hotspot. On macOS the extra VPNs were only tested automatically. MASQUE was not tested against a real server.
- On macOS the reconnect with the kill switch held was only tested automatically, not on a live connection. IPv6-only servers were not tested on a real network, and the IPv6 block was not tested live on Windows or macOS.

<!-- fa -->

### چی اضافه شده
- **VPNهای دیگه کنار سرور اصلی: WireGuard و OpenVPN.** فایل `.conf` یا `.ovpn` رو اضافه می‌کنی و می‌گی کدوم رنج‌ها ازش رد بشن، مثلاً شبکه‌ی شرکت؛ بقیه‌ی اینترنت همون‌طور از سرور V2Ray خودت می‌ره. هیچ‌وقت کل اینترنت یا مسیر شبکه‌های دیگه رو نمی‌گیره: اگه رنجی مال شبکه‌ی خودت باشه یا یه VPN دیگه داشته باشدش، بی‌صدا برش نمی‌داره و بهت نشون می‌ده. kill switch و فایروال و قفل AI هم کنارش کار می‌کنن.
- **صفحه‌ی مسیرها.** یه نقشه از این‌که ترافیکت کجا می‌ره: تونل اصلی، هر VPN، چیزایی که مستقیم می‌رن، چیزایی که بسته‌ان، پراکسی‌ها و هات‌اسپات. روی هر خط بزنی می‌تونی عوضش کنی. تغییرها منتظر «اتصال دوباره» می‌مونن و خودشون اتصالت رو قطع نمی‌کنن.
- **جزئیات شبکه.** کارت‌های شبکه و مسیرهای این کامپیوتر و این‌که هر کدوم مال کدوم برنامه‌ست؛ یعنی می‌بینی sushTun به چی دست می‌زنه و به چی نه. این صفحه فقط می‌خونه.
- **راست‌کلیک روی سرور کامل‌تر شده.** می‌تونی به یه سرور پورت پراکسی خودش رو بدی، چند تا سایت رو ازش رد کنی یا بذاریش توی زنجیره، همه هم‌زمان با تونل اصلی. ستون جدید «کاربرد» نشون می‌ده هر سرور داره چی کار می‌کنه.
- **محافظت هات‌اسپات** (لینوکس). برای دستگاه‌هایی که به هات‌اسپاتت وصلن رنج، پورت یا سایت رو ببند.
- **اتصال خودش رو ترمیم می‌کنه** (صفحه‌ی Security، پیش‌فرض روشن). وقتی وصلی، هر ۲۰ ثانیه چک می‌کنه که واقعاً از تونل جواب برمی‌گرده یا نه. اگه Xray از کار بیفته یا سه بار پشت سر هم جواب نیاد، دوباره به همون سرور وصل می‌شه و اون‌قدر ادامه می‌ده تا درست بشه یا خودت Disconnect بزنی.
- **رفتن به سرور دیگه وقتی این یکی جواب نمی‌ده** (پیش‌فرض خاموش). بعد از چند بار شکست، می‌ره روی سریع‌ترین سروری که قبلاً تست کردی. چون ممکنه کشور خروجیت عوض بشه، باید خودت روشنش کنی.
- **IPv6 موقع اتصال بسته می‌شه** (پیش‌فرض روشن). تونل فقط از IPv4 پشتیبانی می‌کنه، پس روی شبکه‌ای که IPv6 داره ممکن بود آدرس واقعیت دیده بشه. اگه توی شبکه‌ی خودت IPv6 لازم داری، از صفحه‌ی Security خاموشش کن.
- سرورهایی که فقط آدرس IPv6 دارن هم قبول می‌شن. با kill switch کار نمی‌کنن و برنامه همین رو بهت می‌گه.

### چی درست شده
- **kill switch و فایروال موقع اتصال دوباره بسته می‌مونن.** قبلاً بین قطع شدن اتصال قدیمی و وصل شدن جدید برداشته می‌شدن و IP واقعیت یه لحظه دیده می‌شد؛ اگه اتصال جدید شکست می‌خورد، همون‌طور باز می‌موند. حالا تا تونل برنگرده یا خودت Disconnect نزنی، اینترنت بسته‌ست.
- **دبین ۱۲ و ۱۳ و اوبونتو ۲۲.۰۴ و ۲۴.۰۴: فایل ‎.deb نصب نمی‌شد**، چون glibc 2.43 می‌خواست. حالا روی اوبونتو ۲۲.۰۴ ساخته می‌شه و هر نسخه قبل از انتشار روی دبین ۱۲، دبین ۱۳ و اوبونتو ۲۲.۰۴ نصب و اجرا می‌شه. نسخه‌ی portable لینوکس هم همین‌طور ساخته می‌شه.
- **خراب شدن فایل تنظیمات دیگه محافظتت رو خاموش نمی‌کنه.** قبلاً بعد از کرش یا پر شدن دیسک، برنامه با تنظیمات پیش‌فرض بالا می‌اومد و kill switch خاموش می‌شد. حالا نسخه‌ی سالم قبلی برمی‌گرده.
- **سرورها و تنظیماتت رو فقط خود برنامه می‌تونه بخونه.** روی مک و لینوکس، کاربرهای دیگه‌ی همون کامپیوتر هم می‌تونستن بخوننشون. فایل‌های قبلی هم توی اولین اجرا درست می‌شن.
- **سرورهای MASQUE توی نسخه‌ی ۰.۱۶ کار نمی‌کردن**، چون Xray همراه برنامه اصلاً پشتیبانیش نمی‌کرد.
- **با فایروال روشن، سایت‌هایی که روی direct بودن بسته می‌شدن** (مک و لینوکس).
- لاگ helper مک دیگه توی پوشه‌ی مشترک نوشته نمی‌شه.

### امنیت
- Xray-core شد 26.11.9 که مشکل GHSA-5wf9-h793-w73c (شدت بالا) رو حل می‌کنه.
- Xray جدید به VLESS و Trojan بدون رمزنگاری روی آدرس‌های عمومی وصل نمی‌شه. فقط برای همین سرورها هنوز از 26.3.27 استفاده می‌شه که از کار نیفتن. **این سرورها رمزنگاری ندارن؛ اگه می‌تونی برو سراغ TLS یا REALITY.**
- فایل‌های Xray موقع ساخت برنامه با هش ثابت SHA-256 چک می‌شن.

### نکته‌ها
- با یه تونل واقعی توی شبکه‌ی ایزوله‌ی لینوکس تست شد: توی چند بار اتصال دوباره، چه با kill switch و چه با فایروال، حتی یه درخواست هم با IP واقعی بیرون نرفت. بسته شدن IPv6 و اتصال دوباره‌ی زنجیره‌ی سرورها هم همون‌جا چک شد.
- WireGuard و OpenVPN کنار سرور اصلی هم با سرور واقعی همون‌جا تست شدن: OpenVPN اگه بسته بشه خودش برمی‌گرده، و اگه Xray یا خود برنامه از کار بیفته چیزی با IP واقعی بیرون نمی‌ره و چیزی هم جا نمی‌مونه.
- خود OpenVPN همراه برنامه نیست. روی لینوکس از بسته‌ی `openvpn` استفاده می‌شه، روی ویندوز از نصب‌کننده‌ی خود OpenVPN و روی مک فقط از نسخه‌ی MacPorts.
- **روی ویندوز واقعی تست نشده:** هسته‌ی جدید Xray، بسته موندن kill switch موقع اتصال دوباره، و WireGuard یا OpenVPN کنار سرور اصلی. نسخه‌ی ویندوز ساخته می‌شه و تست‌های خودکار سبزن.
- محافظت هات‌اسپات با قانون‌های واقعی nftables چک شده، نه با یه هات‌اسپات Wi-Fi واقعی. روی مک، VPNهای کنار سرور اصلی فقط با تست خودکار چک شدن. MASQUE هم با سرور واقعی تست نشده.
- روی مک، بسته موندن kill switch موقع اتصال دوباره فقط با تست خودکار چک شده، نه روی اتصال زنده. سرورهایی که فقط IPv6 دارن روی شبکه‌ی واقعی تست نشدن، و بسته شدن IPv6 هم روی ویندوز و مک زنده تست نشده.

## v0.16.1

### Added
- **AI lock** (Security page, next to the kill switch, off by default): AI services are reached only through the tunnel, never from your real IP, whether sushTun is connected or not. While disconnected, their names are pointed at 0.0.0.0 in the hosts file; addresses learned through the tunnel are also rejected by the OS firewall (nftables / Windows Firewall / pf) on every interface except the tunnel. It is put back after a reboot and removed on uninstall. The rest of the internet keeps working.

### Fixed
- **Linux: with the kill switch on, bypass and direct rules stopped working.** The blocking routes also caught Xray's own sockets bound to the network card.
- **macOS: bypass and direct could stop working after a network change**, because the route scoped to the network card was lost and only restored when the gateway changed.
- **macOS: the firewall could not be enabled.** `pfctl` prints its token on stderr and it was read from stdout; the pf anchor was also never flushed on removal.

### Notes
- AI lock was checked on real pf (macOS) and on real nftables in an isolated network namespace (Linux). **Not tested on Windows.** Persistence after a reboot and the uninstaller hooks are not tested on any system.
- Limits: an address not learned yet is not blocked by the firewall layer; Google-hosted AI is blocked by name only, so a browser using its own DNS-over-HTTPS gets around it; devices sharing your connection are covered on Linux only; a blocked address shared by a CDN also blocks other sites on it outside the tunnel.

<!-- fa -->

### چی اضافه شده
- **قفل AI** (صفحه‌ی Security، کنار kill switch، پیش‌فرض خاموش): سرویس‌های هوش مصنوعی فقط از داخل تونل در دسترس‌اند و هیچ‌وقت IP واقعی‌ات را نمی‌بینند، چه وصل باشی چه نه. وقتی وصل نیستی اسم‌هایشان در فایل hosts به 0.0.0.0 اشاره می‌کند و آدرس‌هایی که از داخل تونل یاد گرفته شده‌اند هم در فایروال سیستم رد می‌شوند. بعد از reboot برمی‌گردد و با uninstall پاک می‌شود. بقیه‌ی اینترنت مثل قبل کار می‌کند.

### چی درست شده
- **لینوکس: با kill switch روشن، bypass و direct از کار می‌افتادند.**
- **مک: بعد از تغییر شبکه ممکن بود bypass و direct از کار بیفتند.**
- **مک: فایروال روشن نمی‌شد.**

### نکته‌ها
- قفل AI روی مک و لینوکس واقعی تست شده است. **روی ویندوز تست نشده.** ماندن بعد از reboot و uninstaller روی هیچ سیستمی تست نشده.
- محدودیت‌ها: آدرسی که هنوز یاد گرفته نشده در فایروال بلاک نیست؛ سرویس‌های AI گوگل فقط با اسم بلاک می‌شوند (DoH مرورگر دورش می‌زند)؛ دستگاه‌های متصل به هات‌اسپات فقط روی لینوکس پوشش دارند.

## v0.15.0

### Added
- **macOS: route system services through the tunnel** (Security > Advanced, off by default). Some macOS services (Siri and Apple Intelligence, iCloud, Apple search) open connections bound directly to Wi-Fi, so they skip the tunnel's routes and reach Apple from your real IP; Apple then refuses them with "network issue". With the switch on, a pf rule in sushTun's own anchor sends that traffic into the tunnel too. Xray itself runs with a dedicated group id that the rule skips, so its direct traffic is not caught again: Iranian sites, the LAN, DHCP and the proxy server still go direct exactly as before. The rule is removed on disconnect and after a crash.

### Notes
- Checked by hand on one Mac before writing the feature: a pf `route-to` rule moved a root process's traffic into the tunnel (exit US) while the same process with Xray's group id was left alone (exit IR). Not yet verified: the released app end to end with the switch on, IPv6 (the rule is IPv4 only), and the tun2socks fallback.

<!-- fa -->

### چی اضافه شده
- **مک: رد کردن سرویس‌های سیستم از تونل** (Security > Advanced، پیش‌فرض خاموش). بعضی سرویس‌های مک (Siri و Apple Intelligence، iCloud، سرچ اپل) کانکشن‌شون رو مستقیم به Wi-Fi می‌چسبونن، برای همین از routeهای تونل رد نمی‌شن و با IP واقعیت به اپل وصل می‌شن؛ اپل هم ردشون می‌کنه و می‌گه «network issue». با روشن کردن این گزینه یه قانون pf تو anchor خود sushTun این ترافیک رو هم می‌فرسته تو تونل. خود Xray با یه group id جدا اجرا می‌شه که قانون ازش رد می‌شه، پس ترافیک direct خودش دوباره گیر نمی‌افته: سایت‌های ایرانی، LAN، DHCP و سرور پروکسی مثل قبل مستقیم می‌رن. قانون موقع Disconnect و بعد از کرش برداشته می‌شه.

### نکته‌ها
- قبل از نوشتن، روی یه مک دستی تست شد: قانون pf `route-to` ترافیک یه پروسه‌ی root رو برد تو تونل (خروجی US) و همون پروسه با group id ِ Xray دست‌نخورده موند (خروجی IR). هنوز تست نشده: خود نسخه‌ی منتشرشده به‌صورت end to end با گزینه‌ی روشن، IPv6 (قانون فقط IPv4 است) و حالت fallback با tun2socks.

## v0.14.6

### Fixed
- **The kill switch was never installed on macOS, Windows or Linux.** The commands that add the blocking routes were rejected by both systems (macOS: `route add ... -blackhole` with no gateway is "Invalid argument"; Windows: a route with gateway `127.0.0.1` or `::1` is "The parameter is incorrect"), so turning the kill switch on did nothing and the app quietly carried on without it. macOS now names the loopback gateway; Windows uses the loopback interface; Linux puts the route type first (`ip route add blackhole <prefix>`), because `ip route add <prefix> blackhole` is rejected. All three were checked on real machines (Linux in an isolated network namespace) with the app's own commands: the blocking route goes in, traffic to a covered address really is dropped, a route to the tunnel still wins over it, removal deletes only the blocking route, and nothing is left behind.
- **The Linux firewall could not turn on with "allow LAN" enabled.** The IPv6 DHCP rule used `udp6`, which is not an nftables keyword, so the whole table was refused with a syntax error. Checked in an isolated namespace: with the fix the table loads, traffic to the internet is dropped while the proxy server, the LAN, the tunnel and loopback pass, and removing it restores everything.
- **The Windows firewall could not turn on, and its design could not work.** Checked on a real Windows: `netsh` rejects the `group=`, `priority=` and `iface=` arguments, and a block rule always beats an allow rule, so "allow the tunnel, block the rest" cannot be built from allow rules. It now installs two block rules (IPv4 and IPv6) over everything *except* the proxy server, loopback and, with "allow LAN", the LAN / link-local / DHCP, and the IPv4 rule never matches the tunnel's own source address. The profiles' default policy is never changed, so a crash cannot leave outbound blocked by policy. Checked on a real Windows: the internet is refused, the server and LAN pass, traffic from the tunnel's address passes, and removing the rules restores everything.

### Notes
- Not verified: the IPv6 half on macOS and on Windows (neither test machine has IPv6; the Windows rule was accepted by `netsh`), and the macOS firewall layer end to end (its pf anchor loads and unloads fine).

<!-- fa -->

### چی درست شده
- **کیل‌سوییچ نه روی مک نصب می‌شد، نه ویندوز و نه لینوکس.** دستورهایی که مسیرهای بلاک رو اضافه می‌کردن هر دو سیستم رد می‌کردن (مک: `route add ... -blackhole` بدون gateway می‌شه «Invalid argument»؛ ویندوز: مسیر با gateway برابر `127.0.0.1` یا `::1` می‌شه «The parameter is incorrect»). برای همین روشن کردن کیل‌سوییچ هیچ کاری نمی‌کرد و برنامه بی‌صدا بدون اون ادامه می‌داد. مک حالا gateway لوپ‌بک رو می‌ده و ویندوز از اینترفیس لوپ‌بک استفاده می‌کنه. هر دو با خود دستورهای برنامه روی دستگاه واقعی تست شد: مسیر بلاک نصب می‌شه، ترافیک به آدرس زیرپوشش واقعاً قطع می‌شه، مسیر تونل هنوز از اون جلوتره، برداشتن فقط مسیر بلاک رو پاک می‌کنه و چیزی باقی نمی‌مونه.
- **فایروال لینوکس با «Allow LAN» روشن اصلاً بالا نمی‌اومد.** قانون DHCP نسخه‌ی ۶ از `udp6` استفاده می‌کرد که کلمه‌ی nftables نیست و کل جدول با خطای syntax رد می‌شد. تو یک namespace جدا تست شد: جدول لود می‌شه، ترافیک اینترنت بلاک می‌شه ولی سرور پروکسی، LAN، تونل و loopback رد می‌شن و برداشتنش همه‌چیز رو برمی‌گردونه.
- **فایروال ویندوز روشن نمی‌شد و طراحی‌اش هم اصلاً نمی‌تونست کار کنه.** روی ویندوز واقعی دیده شد: `netsh` آرگومان‌های `group=` و `priority=` و `iface=` رو نمی‌پذیره و قانون بلاک همیشه روی قانون اجازه غلبه می‌کنه، پس «تونل رو اجازه بده و بقیه رو ببند» با قانون اجازه ساخته نمی‌شه. حالا دو قانون بلاک (IPv4 و IPv6) روی همه‌چیز *به‌جز* سرور پروکسی، loopback و (با «Allow LAN») LAN و link-local و DHCP نصب می‌شه و قانون IPv4 هیچ‌وقت آدرس مبدأ خود تونل رو نمی‌گیره. سیاست پیش‌فرض پروفایل‌ها هیچ‌وقت عوض نمی‌شه، پس کرش برنامه نمی‌تونه خروجی رو با policy ببنده. روی ویندوز واقعی تست شد: اینترنت رد می‌شه، سرور و LAN رد می‌شن، ترافیک با آدرس تونل رد می‌شه و برداشتن قانون‌ها همه‌چیز رو برمی‌گردونه.

### نکته‌ها
- تست نشده: نیمه‌ی IPv6 روی مک و ویندوز (هیچ‌کدوم IPv6 نداشتن؛ قانون ویندوز رو `netsh` پذیرفت)، و فایروال مک به‌صورت end to end (pf anchor بدون مشکل لود و آنلود می‌شه).

## v0.14.5

### Fixed
- **"Install helper" never worked, so sushTun still asked for your password on every launch.** Found by installing it on a real Mac, where four separate faults showed up one after another:
  - the install script was built with the wrong kind of quoting for AppleScript, so the password prompt never appeared;
  - the background helper opened a system library that does not exist and called the socket API wrongly, so it exited at once;
  - its socket was closed to the signed-in user, so even a running helper could not be reached;
  - reinstalling did not unload the old helper, so it failed with "Input/output error".
  After this, the helper installs, stays running and answers. Update, press Install helper once (one password), then quit and reopen sushTun.

### Notes
- Verified on one Mac: install, the helper staying alive, a version ping, and a launch request being accepted. Not yet verified: a cold start after quitting the app. If it still asks for the password, send the message you see.
- Updating sushTun means pressing Install helper again (one password).

<!-- fa -->

### چی درست شده
- **«Install helper» هیچ‌وقت کار نمی‌کرد و برای همین sushTun هنوز هر بار پسورد می‌خواست.** با نصب روی یه مک واقعی چهار مشکل جدا یکی‌یکی پیدا شد:
  - اسکریپت نصب با quoting اشتباه برای AppleScript ساخته شده بود و پنجره‌ی پسورد اصلاً باز نمی‌شد؛
  - هلپر پس‌زمینه یه کتابخانه‌ی سیستمی رو که وجود نداره باز می‌کرد و API سوکت رو اشتباه صدا می‌زد، پس همون لحظه می‌مرد؛
  - سوکتش به روی کاربر واردشده بسته بود، پس حتی هلپر در حال اجرا هم قابل دسترس نبود؛
  - نصب دوباره، هلپر قبلی رو خاموش نمی‌کرد و با «Input/output error» شکست می‌خورد.
  بعد از این، هلپر نصب می‌شه، زنده می‌مونه و جواب می‌ده. آپدیت کن، یه بار «Install helper» رو بزن (یه پسورد)، بعد برنامه رو ببند و دوباره باز کن.

### نکته‌ها
- روی یه مک تست شده: نصب، زنده موندن هلپر، پینگ نسخه و پذیرفته شدن درخواست اجرا. هنوز تست نشده: شروع سرد بعد از بستن برنامه. اگه هنوز پسورد خواست، پیامی که می‌بینی رو بفرست.
- با هر آپدیت sushTun باید دوباره «Install helper» رو بزنی (یه پسورد).

## v0.14.4

### Fixed
- **There was no way to turn on password-free start.** The Settings > Security row for it only appeared after the helper was already installed, so anyone who dismissed the one-time offer was stuck typing the password on every launch. The row now shows in the installed macOS app with an Install helper button (one password), and says plainly that it is off.

<!-- fa -->

### چی درست شده
- **راهی برای روشن کردن شروع بدون پسورد نبود.** ردیفش تو تنظیمات > امنیت فقط وقتی دیده می‌شد که هلپر از قبل نصب شده بود، پس هر کی پیشنهاد یه‌باره رو بست، مجبور بود هر بار پسورد بزنه. حالا این ردیف تو برنامه‌ی نصب‌شده‌ی مک با دکمه‌ی «Install helper» (یه بار پسورد) هست و صریح می‌گه خاموشه.

## v0.14.3

### Fixed
- **The Security page was cut off on the left and scrolled sideways.** The long built-in AI list made the page wider than the Settings window, so labels and switches were clipped. The list now has its own full-width row and wraps. The status dots in the top box also no longer sit on dark patches.

<!-- fa -->

### چی درست شده
- **صفحه‌ی امنیت از سمت چپ بریده می‌شد و به کنار اسکرول می‌خورد.** لیست بلند هوش مصنوعی صفحه رو از پنجره‌ی تنظیمات پهن‌تر می‌کرد و برچسب‌ها و کلیدها بریده می‌شدن. حالا لیست ردیف کامل خودش رو داره و خط می‌شکنه. نقطه‌های وضعیت بالای صفحه هم دیگه روی لکه‌ی تیره نیستن.

## v0.14.2

### Fixed
- **The VPN died after the network changed and only a manual disconnect and connect fixed it.** When the connection moves to another network adapter (a hotspot to Wi-Fi, a new router), the tunnel is pinned to the old one. The app used to give up silently. It now notices, waits for a second check so a flapping link does not trigger it, then reconnects by itself and shows a notification. Another VPN taking the default route (WireGuard and similar) does not count as a network change.

<!-- fa -->

### چی درست شده
- **بعد از عوض شدن شبکه، وی‌پی‌ان می‌مرد و فقط قطع و وصل دستی درستش می‌کرد.** وقتی اتصال به یه کارت شبکه‌ی دیگه می‌رفت (مثلاً از هات‌اسپات به وای‌فای یا یه مودم جدید)، تونل به کارت قبلی بسته می‌موند و برنامه بی‌صدا ول می‌کرد. حالا متوجه می‌شه، یه بار دیگه چک می‌کنه که قطعی‌وصلی کوتاه نباشه، بعد خودش دوباره وصل می‌شه و یه اعلان نشون می‌ده. اگه یه وی‌پی‌ان دیگه (مثل WireGuard) مسیر پیش‌فرض رو بگیره، تغییر شبکه حساب نمی‌شه.

## v0.14.1

### Fixed
- **The Security page never showed the kill switch as active.** The status banner at the top now reads the live connection and refreshes while the page is open, so it shows what is really protecting you.
- **Changing the kill switch, strict mode or the firewall did nothing visible.** They are read when you connect, so after saving you are now asked to reconnect (the same prompt other connection settings use).
- **The built-in AI list looked like names you had typed.** It now sits in its own line, "Always protected", and your own box starts empty.

<!-- fa -->

### چی درست شده
- **صفحه‌ی امنیت هیچ‌وقت کیل‌سوییچ رو فعال نشون نمی‌داد.** نوار وضعیت بالای صفحه حالا از اتصال زنده می‌خونه و تا وقتی صفحه بازه خودش به‌روز می‌شه، برای همین چیزی رو نشون می‌ده که واقعاً داره ازت محافظت می‌کنه.
- **عوض کردن کیل‌سوییچ، حالت سخت‌گیرانه یا فایروال هیچ اثر دیدنی نداشت.** اینا موقع وصل شدن خونده می‌شن، برای همین بعد از ذخیره حالا ازت می‌پرسه دوباره وصل بشی (همون پیامی که بقیه‌ی تنظیمات اتصال دارن).
- **لیست آماده‌ی هوش مصنوعی شبیه اسم‌هایی بود که خودت نوشتی.** حالا تو یه خط جدا به اسم «همیشه محافظت‌شده» هست و کادر خودت خالی شروع می‌شه.

## v0.14.0

### New
- **Security page in Settings.** One place to stop your real IP from reaching the wrong place, for example an AI account that bans foreign or Iranian IPs. Everything is off by default, and a banner at the top shows only what is really active.
- **Kill switch.** If the VPN drops (Xray stops or the app crashes), the internet is blocked instead of going out with your real IP. It also blocks IPv6, which the tunnel does not carry and which used to leave outside it. Applies from the next connect.
- **Strict mode.** AI sites (ChatGPT, Claude, Gemini and more, you can edit the list) always go through the tunnel, ahead of every "direct" rule such as Iran-direct or your bypass lists, and their names are resolved through the tunnel too. **No direct at all** turns every direct rule off; Iranian sites will be slower or may not open.
- **Leak check.** After connecting, and every couple of minutes, it checks that the exit really is the tunnel, and warns if it is Iran or your real IP. It also looks for DNS and IPv6 leaks. Your full IP is never saved or shown, only a masked form.
- **Alerts.** A notification when the VPN drops or a leak is found, once per incident, plus a new step in the first-run tour that explains all of this.
- **OS firewall (advanced).** The system itself drops anything outside the tunnel, even if the app crashes. Off by default; if something goes wrong you can lose internet until you restart the app, and it protects only while the app runs.
- **macOS: open without the password (optional).** After one password, a small background helper starts the app without asking again. It runs only a root-owned copy of the app, and you can remove it in Settings.

### Fixed
- **Speed test showed every server as Failed on the macOS app,** even though they worked. The test could not verify the server's certificate because the app ships no CA bundle. It now uses the same certificate source as the rest of the app. The chain test had the same problem.

### Notes
- Serverless-only mode always uses your real IP, and nothing is protected before you connect or after you disconnect.
- The kill switch, the firewall and the macOS helper were tested with simulated routes and rules, not yet on a real Linux, Windows or macOS system end to end. They are off by default; try them before relying on them.

<!-- fa -->

### چی اضافه شده
- **صفحه‌ی امنیت تو تنظیمات.** یه جا که جلوی رفتن IP واقعیت به جای اشتباه رو می‌گیره، مثلاً اکانت‌های هوش مصنوعی که IP خارجی یا ایرانی رو بن می‌کنن. همه‌ش پیش‌فرض خاموشه و نوار بالای صفحه فقط چیزی رو نشون می‌ده که واقعاً فعاله.
- **کیل‌سوییچ.** اگه VPN قطع شد (Xray ایستاد یا برنامه کرش کرد)، اینترنت بسته می‌شه، نه اینکه با IP واقعیت بره. IPv6 رو هم می‌بنده، چون تانل اون رو نمی‌بره و قبلاً بیرون از تانل می‌رفت. از اتصال بعدی اعمال می‌شه.
- **حالت سخت‌گیرانه.** سایت‌های هوش مصنوعی (ChatGPT و Claude و Gemini و بقیه، لیستش قابل ویرایشه) همیشه از تانل می‌رن، جلوتر از هر قانون «مستقیم» مثل ایران مستقیم یا لیست‌های بای‌پس خودت، و اسمشون هم از تانل حل می‌شه. **اصلاً مستقیم نباشه** همه‌ی قانون‌های مستقیم رو خاموش می‌کنه؛ سایت‌های ایرانی کندتر می‌شن یا شاید باز نشن.
- **بررسی نشت.** بعد از اتصال و هر چند دقیقه یه بار چک می‌کنه خروجی واقعاً تانله، و اگه ایران بود یا IP واقعیت، خبرت می‌کنه. نشت DNS و IPv6 رو هم می‌گرده. IP کاملت هیچ‌وقت ذخیره یا نشون داده نمی‌شه، فقط یه شکل پوشیده‌ش.
- **هشدار.** وقتی VPN قطع شد یا نشتی پیدا شد، یه اعلان می‌آد، برای هر اتفاق یه بار، و یه قدم جدید تو تور اول‌بار همه‌ی اینا رو توضیح می‌ده.
- **فایروال سیستم‌عامل (پیشرفته).** خود سیستم هر چیزی رو که بیرون از تانل بره می‌اندازه، حتی اگه برنامه کرش کنه. پیش‌فرض خاموشه؛ اگه یه جا اشتباه بشه ممکنه اینترنتت قطع بشه تا برنامه رو دوباره بزنی، و فقط تا وقتی برنامه بازه محافظت می‌کنه.
- **مک: بدون پسورد باز بشه (اختیاری).** بعد از یه بار پسورد، یه کمک‌کننده‌ی کوچیک پس‌زمینه برنامه رو بدون پرسیدن باز می‌کنه. فقط یه کپی از برنامه رو اجرا می‌کنه که مال root باشه، و از تنظیمات می‌تونی حذفش کنی.

### چی درست شده
- **تست سرعت تو برنامه‌ی مک همه‌ی سرورها رو Failed نشون می‌داد،** با اینکه کار می‌کردن. تست نمی‌تونست گواهی سرور رو چک کنه چون برنامه خودش CA همراه نداره. حالا از همون منبع گواهی بقیه‌ی برنامه استفاده می‌کنه. تست زنجیره هم همین مشکل رو داشت.

### نکته
- حالت «فقط سرورلس» همیشه از IP واقعیت می‌ره، و قبل از وصل شدن و بعد از قطع، چیزی محافظت نمی‌شه.
- کیل‌سوییچ، فایروال و کمک‌کننده‌ی مک با روت و قانون‌های شبیه‌سازی‌شده تست شدن، نه هنوز سرتاسری روی یه لینوکس، ویندوز یا مک واقعی. پیش‌فرض خاموشن؛ قبل از اینکه بهشون تکیه کنی خودت امتحانشون کن.

## v0.13.0

### New
- **MASQUE servers.** You can now add a MASQUE server (CONNECT-IP over HTTP/2 or HTTP/3): by hand in the server editor, from an Xray JSON outbound, or from a share link. It signs in with a username and password or with a WARP identity (private key, public key, addresses), and **Import identity…** fills the identity in from pasted JSON. TLS name, host, path, pinned certificate and the h2/h3 choice are all in the form.
- **Test MASQUE endpoint.** A probe in the editor starts a throwaway local Xray and makes one real request through it, so you see whether the endpoint answers before you connect. It can be cancelled, has a time limit, and never shows the pasted key in an error.
- **MASQUE as the first link of a chain.** Over HTTP/2 only; HTTP/3 and MASQUE further down the chain are refused with a message until they are proven.

### Notes
- Tested against the bundled Xray on a local loopback server and with dummy keys. It has not yet been tried against a real WARP or MASQUE service, so treat it as new.
- An elevated save of the identity file is written as your own user at mode 0600 from the first byte.

<!-- fa -->

### چی اضافه شده
- **سرور MASQUE.** حالا می‌تونی سرور MASQUE (CONNECT-IP روی HTTP/2 یا HTTP/3) اضافه کنی: دستی تو ویرایشگر سرور، از outbound جیسون Xray، یا از لینک اشتراک. با نام‌کاربری و رمز یا با هویت WARP (کلید خصوصی، کلید عمومی، آدرس‌ها) وصل می‌شه، و دکمه‌ی **Import identity…** هویت رو از جیسونی که پیست می‌کنی پر می‌کنه. اسم TLS، host، path، گواهی پین‌شده و انتخاب h2/h3 همه تو فرم هستن.
- **تست اندپوینت MASQUE.** یه تست تو ویرایشگر یه Xray موقت محلی بالا میاره و یه درخواست واقعی ازش رد می‌کنه، تا قبل از وصل شدن ببینی اندپوینت جواب می‌ده یا نه. قابل لغوه، سقف زمان داره و کلیدی که پیست کردی هیچ‌وقت تو پیام خطا نمی‌آد.
- **MASQUE به‌عنوان حلقه‌ی اول زنجیره.** فقط روی HTTP/2؛ HTTP/3 و MASQUE تو حلقه‌های بعدی تا وقتی ثابت نشده با پیام رد می‌شن.

### نکته
- با Xray همراه برنامه روی یه سرور لوکال و با کلیدهای ساختگی تست شده. هنوز روی سرویس واقعی WARP یا MASQUE امتحان نشده، پس جدید حسابش کن.
- ذخیره‌ی فایل هویت با دسترسی بالا (elevated) به اسم خود کاربر و با mode 0600 از همون بایت اول نوشته می‌شه.

## v0.12.1

### Fixed
- **Windows: the app no longer crashes at start on PCs running McAfee Endpoint Security.** It now loads its own C++ runtime first, so the copy McAfee injects into the process can no longer take its place.

<!-- fa -->

### چی درست شده
- **ویندوز: برنامه روی سیستم‌هایی که McAfee Endpoint Security روشنه دیگه موقع استارت کرش نمی‌کنه.** حالا اول از همه runtime C++ خودش رو لود می‌کنه، برای همین کپی‌ای که McAfee تو پروسه می‌ندازه دیگه جاش رو نمی‌گیره.

## v0.12.0

### New
- **Serverless.** A new button next to Connect sends the TLS handshake to your first server (or the first link of a chain) out in small pieces, so filtering that reads the server name from it misses it. And in the header's ⋯ menu, **Connect with Serverless only** connects with no server at all: sites are reached straight from your own network with name (SNI) filtering and DNS poisoning dodged. Your IP stays Iranian, so services that block Iran still won't open. Both were in the 0.12.0 pre-releases; they are now on for everyone.
- **Newer Xray core.** Releases now ship Xray 26.10.31.

### Fixed
- **Serverless only no longer goes dead right after connecting:** DNS now runs over two separate connections at once and takes whichever answers first, so one stalled handshake can no longer leave every site without an address.

<!-- fa -->

### چی اضافه شده
- **سرورلس.** یه دکمه‌ی جدید کنار Connect، دست‌دادن TLS رو به اولین سرورت (یا اولین حلقه‌ی زنجیره) تیکه‌تیکه می‌فرسته، برای همین فیلترینگی که اسم سرور رو ازش می‌خونه نمی‌بینتش. تو منوی ⋯ بالای صفحه هم **اتصال فقط با سرورلس** هست: بدون هیچ سروری وصل شو؛ سایت‌ها مستقیم از اینترنت خودت باز می‌شن و از فیلترینگ اسم (SNI) و DNS مسموم رد می‌شن. IPت ایرانی می‌مونه، پس سرویس‌هایی که ایران رو تحریم کردن باز نمی‌شن. هر دو تو پیش‌انتشارهای ۰.۱۲.۰ بودن و حالا برای همه فعالن.
- **هسته‌ی Xray جدیدتر.** ریلیزها از این به بعد Xray نسخه‌ی 26.10.31 رو همراهشون دارن.

### چی درست شده
- **«فقط سرورلس» دیگه بعد از وصل شدن از کار نمی‌افته:** DNS حالا هم‌زمان از دو اتصال جدا می‌ره و جواب هر کدوم زودتر برسه استفاده می‌شه، پس یه دست‌دادن گیرکرده دیگه نمی‌ذاره هیچ سایتی آدرس نگیره.

## v0.12.0b2

Pre-release: for testing. The in-app updater does not offer it; download it from this page.

### Fixed
- **Serverless only no longer goes dead right after connecting.** On some connections roughly one handshake in five stalls, and DNS ran over a single connection: when that one stalled, no site got an address for over a minute. DNS now runs over two separate connections at once and takes whichever answers first.

<!-- fa -->

نسخه‌ی پیش‌انتشار، برای تست. آپدیت خودکار داخل برنامه پیشنهادش نمی‌ده؛ از همین صفحه دانلودش کن.

### چی درست شده
- **«فقط سرورلس» دیگه بعد از وصل شدن از کار نمی‌افته.** رو بعضی اینترنت‌ها تقریباً از هر پنج تا دست‌دادن یکی گیر می‌کنه، و DNS فقط از یه اتصال می‌رفت: اگه همون گیر می‌کرد، تا بیشتر از یه دقیقه هیچ سایتی آدرس نمی‌گرفت. حالا DNS هم‌زمان از دو اتصال جدا می‌ره و جواب هر کدوم زودتر برسه استفاده می‌شه.

## v0.12.0b1

Pre-release: for testing. The in-app updater does not offer it; download it from this page.

### New
- **Serverless button.** A new button next to Connect. When it is on, the first server of your connection (a single server, or the first link of a chain) is reached through a local outbound that sends the TLS handshake out in small pieces, so filtering that reads the server name from it misses it. It works with TLS and REALITY servers; a server without TLS, and Hysteria2 or WireGuard servers, are refused with a message. Off by default, and an untouched install builds exactly the config it did before.
- **Connect with Serverless only.** In the header's ⋯ menu: connect with no server at all. Sites are reached straight from your own network, with name (SNI) filtering and DNS poisoning dodged: DNS comes over DoH that itself goes out in pieces, the filter's fake answers (10.10.34.x) are dropped, and QUIC is blocked so browsers use TCP. **Your IP stays Iranian**, so services that block Iran and sites whose IP addresses are blocked outright still won't open; a warning says so the first time.

<!-- fa -->

نسخه‌ی پیش‌انتشار، برای تست. آپدیت خودکار داخل برنامه پیشنهادش نمی‌ده؛ از همین صفحه دانلودش کن.

### چی اضافه شده
- **دکمه‌ی سرورلس.** یه دکمه‌ی جدید کنار Connect. وقتی روشنه، اولین سرور اتصالت (یه سرور تنها، یا اولین حلقه‌ی زنجیره) از یه مسیر محلی وصل می‌شه که دست‌دادن TLS رو تیکه‌تیکه می‌فرسته، برای همین فیلترینگی که اسم سرور رو ازش می‌خونه نمی‌بینتش. با سرورهای TLS و REALITY کار می‌کنه؛ سرور بدون TLS و سرورهای Hysteria2 و WireGuard با پیام رد می‌شن. پیش‌فرض خاموشه و اگه دستش نزنی کانفیگ دقیقاً مثل قبل ساخته می‌شه.
- **اتصال فقط با سرورلس.** تو منوی ⋯ بالای صفحه: بدون هیچ سروری وصل شو. سایت‌ها مستقیم از اینترنت خودت باز می‌شن و از فیلترینگ اسم (SNI) و DNS مسموم رد می‌شن: DNS از DoH میاد که خودش هم تیکه‌تیکه می‌ره، جواب‌های قلابی فیلتر (10.10.34.x) دور ریخته می‌شن و QUIC بسته می‌شه که مرورگر با TCP بره. **IPت ایرانی می‌مونه**، پس سرویس‌هایی که ایران رو تحریم کردن و سایت‌هایی که IPشون کامل بسته شده باز نمی‌شن؛ بار اول یه هشدار همینو می‌گه.

## v0.11.1

### New
- **A Fedora / RHEL package.** Releases now include `sushtun-<version>-1.x86_64.rpm`, built on Fedora itself: `sudo dnf install ./sushtun-*.rpm`. Like the `.deb`, it adds sushTun to the app menu and keeps settings in `/var/lib/sushtun`. An installed rpm is not replaced by the in-app updater; the update window sends you to the release page for the new file.
- **WebSocket servers can be used in proxy chains.** A WebSocket hop works anywhere in a chain, as long as two WebSocket hops are not next to each other: with Xray 26.3.27, back-to-back WebSocket hops lose responses when a connection closes, so that combination is refused with a message. Put another transport (TCP, gRPC, HTTPUpgrade) between them.

### Fixed
- **Fedora and other distros: HTTPS downloads (subscriptions, update check, geo files) no longer fail with "unable to get local issuer certificate".** The packaged app looked for the certificate bundle where Ubuntu keeps it; it now falls back to the usual locations on Fedora, Arch, openSUSE and others. Certificate checking is never turned off. When no bundle is found at all, the error now says so.
- **A failed Xray start leaves a reason in the log.** If Xray cannot be started (missing file, permission denied, SELinux) or dies without printing anything, the cause or exit code is written to `xray.log` instead of leaving it empty.

<!-- fa -->

### چی اضافه شده
- **پکیج مخصوص فدورا / RHEL.** تو ریلیزها حالا یه فایل `sushtun-<version>-1.x86_64.rpm` هست که روی خود فدورا ساخته می‌شه: `sudo dnf install ./sushtun-*.rpm`. مثل `.deb` برنامه رو تو منوی برنامه‌ها می‌ذاره و تنظیمات رو تو `/var/lib/sushtun` نگه می‌داره. آپدیت خودکار داخل برنامه روی rpm نصب‌شده فایل رو عوض نمی‌کنه و تو پنجره‌ی آپدیت می‌فرستت صفحه‌ی ریلیز برای فایل جدید.
- **سرور WebSocket تو زنجیره‌ی پروکسی کار می‌کنه.** هاپ WebSocket هر جای زنجیره می‌تونه باشه، به شرطی که دو هاپ WebSocket کنار هم نباشن: با Xray 26.3.27 دو WebSocket پشت‌سرهم موقع بسته شدن اتصال جواب رو از دست می‌دن، برای همین این ترکیب با پیام رد می‌شه. بینشون یه ترنسپورت دیگه (TCP، gRPC یا HTTPUpgrade) بذار.

### چی درست شده
- **فدورا و بقیه‌ی توزیع‌ها: دانلودهای HTTPS (ساب‌اسکریپشن، چک آپدیت، فایل‌های geo) دیگه با خطای «unable to get local issuer certificate» رد نمی‌شن.** برنامه‌ی پکیج‌شده بسته‌ی گواهی‌ها رو همون‌جایی می‌گشت که اوبونتو نگه می‌داره؛ حالا مسیرهای رایج فدورا، آرچ، اوپن‌سوزه و بقیه رو هم امتحان می‌کنه. بررسی گواهی هیچ‌وقت خاموش نمی‌شه. اگه هیچ بسته‌ای پیدا نشه هم خطا همین رو می‌گه.
- **اگه Xray بالا نیاد، دلیلش تو لاگ می‌مونه.** وقتی Xray اجرا نمی‌شه (فایل نیست، دسترسی نداره، SELinux) یا بدون هیچ خروجی می‌میره، علت یا exit code تو `xray.log` نوشته می‌شه، نه یه فایل خالی.

## v0.11.0

### New
- **XHTTP servers can be used in proxy chains.** An XHTTP server now works as the first, a middle or the last hop, in every mode (`stream-one`, `stream-up`, `packet-up`). A server that uses separate download settings (`downloadSettings`) is still refused in a chain, with a clear message, because Xray sends that download half straight out instead of through the earlier hops.
- **Sites you bypass can be looked up outside the tunnel.** New option in the DNS page, "Resolve bypassed sites with this computer's own DNS": the sites in Routing → bypass are resolved through your own network's DNS servers (read when you connect) instead of through the tunnel, so their lookups no longer leave through the tunnel's resolvers. It is off by default and does nothing when Domestic DNS is filled in, since that one wins. It takes effect on the next connect.
- **A hint under the bypass list** says that bypassed sites still resolve through the tunnel unless Domestic DNS or the new option is set.

### Fixed
- **Bypass entries are cleaned up.** `*.example.com`, upper-case names, stray dots and duplicates in the bypass and force-through-tunnel lists now become a single, valid `domain:` rule; `ext:`, `geosite:` and `regexp:` entries are left exactly as typed.
- **Windows: exporting a backup no longer crashes.** Saving the backup file failed with an error on Windows.
- **The bundled Xray is now a fixed, tested release (26.3.27)** instead of whatever was newest when a build was made. Newer cores (26.5.9 onwards) stopped passing our chain tests, so builds follow the release the chains are verified on until the newer ones are checked.

<!-- fa -->

### چی اضافه شده
- **سرور XHTTP تو زنجیره‌ی پروکسی کار می‌کنه.** حالا یه سرور XHTTP می‌تونه هاپ اول، وسط یا آخر باشه، تو همه‌ی حالت‌ها (`stream-one`، `stream-up`، `packet-up`). سروری که تنظیمات دانلود جدا (`downloadSettings`) داره هنوز تو زنجیره قبول نمی‌شه و پیام واضح می‌گیری، چون Xray نیمه‌ی دانلودش رو مستقیم می‌فرسته و از هاپ‌های قبلی رد نمی‌کنه.
- **سایت‌های مستقیم رو می‌شه بیرون از تونل ترجمه کرد.** یه گزینه‌ی جدید تو صفحه‌ی DNS: «ترجمه سایت‌های مستقیم با DNS خود این کامپیوتر». سایت‌های بخش routing → مستقیم با DNS خود شبکه‌ات (که موقع وصل شدن خونده می‌شه) ترجمه می‌شن، نه از تونل، پس ترجمه‌ی اسم اون سایت‌ها دیگه از resolverهای تونل رد نمی‌شه. پیش‌فرضش خاموشه و وقتی «DNS داخلی» پر باشه کاری نمی‌کنه، چون اون اولویت داره. تو وصل شدن بعدی اعمال می‌شه.
- **یه راهنما زیر لیست مستقیم‌ها** می‌گه سایت‌های مستقیم هنوز از تونل ترجمه می‌شن، مگه اینکه «DNS داخلی» یا گزینه‌ی جدید تنظیم باشه.

### چی درست شده
- **ورودی‌های لیست مستقیم تمیز می‌شن.** `*.example.com`، حروف بزرگ، نقطه‌ی اضافه و تکراری‌ها تو لیست مستقیم و اجبار به تونل حالا یه قانون `domain:` درست می‌شن؛ ورودی‌های `ext:` و `geosite:` و `regexp:` همون‌طور که نوشتی می‌مونن.
- **ویندوز: گرفتن بکاپ دیگه کرش نمی‌کنه.** ذخیره‌ی فایل بکاپ تو ویندوز با خطا تموم می‌شد.
- **Xray داخل برنامه حالا یه نسخه‌ی ثابت و تست‌شده‌ست (۲۶.۳.۲۷)** نه هر چی موقع ساخت بیلد تازه‌تر بود. هسته‌های جدیدتر (از ۲۶.۵.۹ به بعد) تست‌های زنجیره‌ی ما رو رد نمی‌کردن، پس بیلدها با نسخه‌ای که زنجیره‌ها روش تأیید شده می‌ساختن تا بقیه بررسی بشن.

## v0.10.2

### New
- **A server list that stays fast with thousands of servers.** Opening it, sorting, deleting and reloading took seconds with 2,000 servers; now each is well under a tenth of a second. Servers that tie in a sort always keep the order of the list, whatever you sorted by before.
- **Faster imports.** Parsing links, JSON subscriptions and routing rule files is up to 2.5x quicker.

### Fixed
- **Dialogs no longer pile up in memory.** Every time you opened and closed Settings, DNS, Routing, Import or an editor, a hidden copy stayed behind until you quit.
- **Safer imports.** A server file or subscription can no longer write outside the servers folder or overwrite another server, one broken entry in a subscription no longer fails the whole refresh, and a damaged settings file can no longer stop you from connecting.
- **Connecting and disconnecting clean up more reliably.** If connecting fails while DNS is being changed, DNS is put back; every cleanup step still runs when another one fails; a missing Xray file or an address that does not resolve gives a clear message; and a stuck Xray can no longer hang a disconnect. On macOS the DNS backup no longer picks up messages written in the system language.
- **Quitting while connected** no longer leaves the tunnel health check running.

<!-- fa -->

### چی اضافه شده
- **لیست سرورها با هزاران سرور هم روون کار می‌کنه.** با ۲۰۰۰ سرور باز شدن، مرتب‌کردن، حذف و reload چند ثانیه طول می‌کشید، حالا هر کدوم کمتر از یک‌دهم ثانیه‌ست. سرورهایی که تو مرتب‌سازی مساوی‌ان همیشه به ترتیب خود لیست می‌مونن، مهم نیست قبلاً با چی مرتب کرده بودی.
- **import سریع‌تر شد.** خوندن لینک، ساب‌اسکریپشن JSON و فایل قوانین routing تا ۲.۵ برابر سریع‌تره.

### چی درست شده
- **پنجره‌ها دیگه حافظه جمع نمی‌کنن.** هر بار تنظیمات، DNS، routing، import یا ویرایشگر رو باز و بسته می‌کردی، یه کپی مخفی تا موقع بستن برنامه می‌موند.
- **import امن‌تر شد.** یه فایل سرور یا ساب‌اسکریپشن دیگه نمی‌تونه بیرون پوشه‌ی سرورها بنویسه یا یه سرور دیگه رو خراب کنه، یه ورودی خراب تو ساب‌اسکریپشن کل آپدیت رو خراب نمی‌کنه، و فایل تنظیمات خراب جلوی وصل شدن رو نمی‌گیره.
- **قطع و وصل مطمئن‌تر شد.** اگه وسط عوض کردن DNS وصل شدن خراب بشه، DNS برمی‌گرده؛ هر مرحله‌ی پاک‌سازی حتی وقتی یکی دیگه خطا بده انجام می‌شه؛ اگه فایل Xray نباشه یا آدرس سرور resolve نشه پیام واضح می‌گیری؛ و Xrayـی که گیر کرده دیگه قطع شدن رو نمی‌خوابونه. تو مک بکاپ DNS دیگه پیام‌های به زبان سیستم رو جای آدرس برنمی‌داره.
- **بستن برنامه وقتی وصلی** دیگه چک سلامت تونل رو روشن نمی‌ذاره.

## v0.10.1

### New
- **Menu-bar icon shows the connection at a glance.** Disconnected, the menu-bar (tray) icon is the sushTun mascot; connected, it becomes the flag of the country your traffic really exits from, and switches with it. When the country is unknown it shows the mascot with a green dot instead of a wrong flag, amber while connecting, and the tooltip names the state, the server and the country.
- **Lighter and faster to start.** Heavy pieces the window doesn't need right away (the QR-code library, the network stack behind update/subscription/geo checks, the settings and import dialogs, the Persian translation table in English mode) now load only when first used, and the flag icons cache is bounded. Startup uses about 6 MB less memory and the macOS app bundle shrank by ~27 MB (unused Qt pieces like QtQml, QtQuick, QtPdf and Qt's own translations are no longer shipped).
- **Quieter tunnel logging.** Xray no longer writes a line to the log for every single connection (that output landed in `xray.log` and kept the log follower and the Activity page busy); only real warnings and errors are logged, as before.

### Fixed
- **Disconnecting is fast now.** The button used to leave the window looking connected for seconds while a dozen network commands ran one by one, and a stuck helper could hold the disconnect open with no bound at all. The button now says it is disconnecting at once, the cleanup steps run side by side, and every helper call gives up after a few seconds instead of hanging forever.
- **Less battery use while the window is hidden.** Hiding sushTun to the menu bar (or minimising it) now pauses everything that only feeds the window: the 2-second status refresh stops, the log view stops re-laying-out lines and the tunnel health check slows from every 15 seconds to every minute. Showing the window resumes it all at once. Repeated status updates that changed nothing no longer repaint their labels either.
- **macOS: copy and paste now work.** The window runs with administrator rights, and in that state Qt cannot reach the macOS clipboard at all, so Cmd+V found nothing and a copied link never left the app. Paste, copy and cut in text fields, the paste-to-import shortcut, the routing import and export, and the share-link copy button now use your own clipboard directly.
- **macOS: no second "sushTun" in the Dock and Cmd+Tab.** The helper that asks for the administrator password used to stay alive for the whole session, and macOS listed it as another copy of the app. It now exits as soon as the password is accepted, and a start that fails right away (privacy protection) is still recognised.
- **macOS: a proper menu bar.** The app menu now has About sushTun, Settings… (`Cmd+,`), Hide sushTun (`Cmd+H`) and Quit sushTun (`Cmd+Q`), and there are Edit (Cut/Copy/Paste/Select All), Window (Minimize, Zoom, Close Window) and Help menus with Mac-standard shortcuts. A login launch always starts in the menu bar instead of popping a window (and asking for the password) right after login, and notifications stay quiet while you are looking at the window. The update screen for an installed app names the `sushTun-macos.dmg` file to download.
- **macOS: closing the window hides it instead of quitting, and the Dock brings it back.** The red button (or Cmd+W) now always hides the window while the tunnel keeps running — before, with no tray icon it quit the app and cut the tunnel. Clicking the Dock icon brings a hidden window back; quitting stays Cmd+Q or Quit.
- **macOS: the menu-bar icon is back.** The administrator copy used to start outside your login session, so macOS kept its menu-bar icon (and, on the side, the Dock and the clipboard) away from it. It now starts inside your session — still with administrator rights — so the icon shows up as it should.
- **A cleaner menu-bar icon when disconnected.** The idle icon used to shrink the whole colourful app tile into the menu bar, where it looked like a heavy dark square next to the system's simple monochrome icons. It is now a plain sushi-roll-with-chopsticks glyph that macOS tints itself for light and dark menu bars, like every other menu-bar icon; the connecting (amber) and unknown-country (green) badges and the connected flags are unchanged.
- **Pasting share links together with a WireGuard config no longer loses the links.** If one paste held a WireGuard `.conf` and server links, only the WireGuard server was imported and the links were silently dropped; now everything in the paste is imported, and a broken config no longer takes the links down with it.

<!-- fa -->

### چی اضافه شده
- **آیکون منو بار نشون می‌ده وصلی یا نه.** وصل نباشی لوگوی sushTun رو می‌بینی، وصل باشی پرچم کشوری که ترافیکت ازش بیرون می‌زنه. کشور معلوم نباشه لوگو با نقطه‌ی سبز می‌بینی، و موقع وصل شدن با نقطه‌ی نارنجی.
- **برنامه سبک‌تر باز می‌شه.** حدود ۶ مگ حافظه‌ی کمتر می‌گیره و حجم نسخه‌ی مک ۲۷ مگ کمتر شد.
- **لاگ خلوت‌تر شد.** دیگه برای هر اتصال یه خط نمی‌نویسه، فقط هشدار و خطا.

### چی درست شده
- **قطع کردن سریع شد.** Disconnect رو بزنی همون لحظه قطع می‌شه. قبلاً چند ثانیه گیر می‌کرد و هنوز وصل نشون می‌داد.
- **وقتی پنجره بسته یا minimize باشه باتری کمتر می‌خوره.** برنامه کارهای اضافه‌اش رو می‌ذاره کنار و با باز کردن پنجره دوباره شروع می‌کنه.
- **مک: کپی و پیست کار می‌کنه.** قبلاً Cmd+V چیزی پیست نمی‌کرد و چیزی که کپی می‌کردی به بیرون از برنامه نمی‌رسید.
- **مک: تو Dock و Cmd+Tab دیگه دو تا sushTun نمی‌بینی.**
- **مک: منوی برنامه کامل شد.** About، Settings (`Cmd+,`)، Hide و Quit، و منوهای Edit و Window و Help. بعد از لاگین هم برنامه فقط تو منو بار باز می‌شه و پنجره‌ای جلوت نمیاد.
- **مک: بستن پنجره برنامه رو نمی‌بنده.** دکمه‌ی قرمز یا `Cmd+W` فقط پنجره رو قایم می‌کنه و تونل وصل می‌مونه. با کلیک رو آیکون Dock پنجره برمی‌گرده. برای بستن کامل `Cmd+Q` بزن.
- **مک: آیکون منو بار دوباره نشون داده می‌شه.** قبلاً اصلاً نمیومد.
- **مک: آیکون موقع قطع بودن ساده‌تر شد.** یه سوشی تک‌رنگ که با منو بار روشن و تیره خودش جور می‌شه.
- **اگه لینک سرور و کانفیگ وایرگارد رو با هم پیست کنی، هر دو import می‌شن.** قبلاً لینک‌ها بی‌صدا حذف می‌شدن.

## v0.10.0

### New
- **HTTP and SOCKS proxies as servers.** Add an HTTP proxy (optionally over TLS) or a SOCKS5 proxy, with or without a username and password, like any other server: import it from a `http://`, `https://`, `socks://` or `socks5://` link (v2rayN's format too), edit it, test it, connect through it, share it, or use it as a hop in a chain.

### Fixed
- **Linux on Wayland:** sushTun no longer fails to open its window with "could not connect to display" or a missing `xcb` plugin. On a Wayland session it now uses Wayland directly and falls back to X11 only when needed, so `QT_QPA_PLATFORM=wayland` is no longer necessary. The `.deb` now installs `libxcb-cursor0`, which Qt needs on X11.

<!-- fa -->

### چی اضافه شده
- **پراکسی HTTP و SOCKS به‌عنوان سرور:** حالا می‌تونی یه پراکسی HTTP (با TLS یا بدونش) یا SOCKS5 رو، با یوزر و پسورد یا بدونش، مثل هر سرور دیگه اضافه کنی: از لینک `http://`، `https://`، `socks://` یا `socks5://` (فرمت v2rayN هم) import کنی، ویرایشش کنی، تستش کنی، باهاش وصل شی، share کنی، یا تو زنجیره ازش استفاده کنی.

### چی درست شده
- **لینوکس با Wayland:** دیگه پنجره‌ی sushTun با خطای «could not connect to display» یا نبودن پلاگین `xcb` باز نشدن نمی‌مونه. روی Wayland حالا مستقیم از خود Wayland استفاده می‌کنه و فقط اگه لازم باشه سراغ X11 می‌ره، پس دیگه لازم نیست `QT_QPA_PLATFORM=wayland` رو دستی بذاری. پکیج `.deb` هم حالا `libxcb-cursor0` رو که Qt روی X11 لازم داره خودش نصب می‌کنه.

## v0.9.2

### New
- **Subscriptions in JSON format** (a list of Xray configs, plain or base64) now import, not just link lists.
- **Share links keep more settings:** VMess servers using gRPC or XHTTP, and Shadowsocks servers with a WebSocket or HTTP-obfs plugin, now get a share link that brings everything across.

### Fixed
- **Stuck on "Connected" with no way out:** if Windows or macOS refused to put your DNS back on disconnect, sushTun could get stuck. Now it always disconnects, gives the adapter normal (DHCP) DNS so you have internet, and tries your original DNS again on the next launch or connect.
- **Windows:** sushTun no longer closes v2rayN's or another app's Xray when you disconnect, and finds its own Xray even when your Windows user name or folder is in Persian.
- **Windows:** the window no longer stutters every two seconds while disconnected.
- **Windows:** if a route cannot be added, connecting now stops with a clear message instead of saying "Connected" with nothing in the tunnel. The same now applies on macOS.
- **A missing or blocked Xray file** (for example removed by antivirus) now gives a clear error and leaves your network untouched.
- **Persian digits** (like ۸۰۸۰) in a routing port, a forward or a Hysteria2 port range no longer stop the tunnel from starting.
- **An adapter name with a quote or backslash** no longer breaks the config.
- **Imports:** links from panels made for v2rayN (with doubly-encoded paths) import correctly again, and subscriptions with odd base64 line breaks or spacing work.
- **Linux:** picks the right internet connection when there are several (multipath or a disconnected cable), and checks that DNS really goes through the tunnel.
- **Updates:** a portable copy on a USB stick (FAT/exFAT) can update itself again, and Linux on ARM is no longer offered the wrong file.
- **Backups:** restoring a damaged or malicious backup file can no longer fill up memory.
- **Chain test** stops at the first broken link instead of testing the rest for nothing.
- **Speed test:** two servers in one test no longer try to use the same port.

<!-- fa -->

### چی اضافه شده
- **سابسکریپشن‌های JSON** (لیستی از کانفیگ‌های Xray، چه ساده چه base64) هم حالا import می‌شن، نه فقط لیست لینک.
- **لینک share تنظیمات بیشتری رو با خودش می‌بره:** سرورهای VMess با gRPC یا XHTTP، و Shadowsocks با پلاگین WebSocket یا HTTP-obfs، حالا یه لینک share می‌گیرن که همه‌چی رو کامل منتقل می‌کنه.

### چی درست شده
- **گیر کردن روی «وصل» بدون راه خروج:** اگه ویندوز یا مک موقع قطع کردن قبول نمی‌کرد DNS رو برگردونه، sushTun ممکن بود گیر کنه. حالا همیشه قطع می‌شه، DNS کارت‌شبکه رو می‌ذاره روی حالت عادی (DHCP) که اینترنتت قطع نمونه، و دفعه‌ی بعد که برنامه رو باز کنی یا وصل شی، DNS اصلی‌ات رو دوباره برمی‌گردونه.
- **ویندوز:** دیگه موقع قطع کردن، Xrayِ v2rayN یا برنامه‌های دیگه رو نمی‌بنده، و حتی اگه اسم کاربری یا پوشه‌ات فارسی باشه Xray خودش رو پیدا می‌کنه.
- **ویندوز:** وقتی وصل نیستی، پنجره دیگه هر دو ثانیه یه بار گیر نمی‌کنه.
- **ویندوز:** اگه route اضافه نشه، اتصال با یه پیام واضح متوقف می‌شه، نه اینکه بگه «وصل» و هیچی از تونل رد نشه. همین حالا روی مک هم هست.
- **اگه فایل Xray گم شده باشه یا بلاک شده باشه** (مثلاً آنتی‌ویروس پاکش کرده باشه)، یه خطای واضح می‌گیری و شبکه‌ات دست‌نخورده می‌مونه.
- **عدد فارسی** (مثل ۸۰۸۰) توی پورت قانون routing، فوروارد یا رنج پورت Hysteria2 دیگه جلوی بالا اومدن تونل رو نمی‌گیره.
- **اسم کارت‌شبکه‌ای که کوتیشن یا بک‌اسلش داره** دیگه کانفیگ رو خراب نمی‌کنه.
- **import:** لینک پنل‌هایی که برای v2rayN ساخته شدن (با path دوبار encode‌شده) دوباره درست import می‌شن، و سابسکریپشن‌هایی که base64شون فاصله یا خط‌شکستگی عجیب داره هم کار می‌کنن.
- **لینوکس:** وقتی چند تا اتصال اینترنت هست (multipath یا کابلِ قطع)، اتصال درست رو انتخاب می‌کنه، و چک می‌کنه DNS واقعاً از تونل رد بشه.
- **آپدیت:** نسخه‌ی پرتابل روی فلش (FAT/exFAT) دوباره می‌تونه خودش رو آپدیت کنه، و به لینوکس ARM دیگه فایل اشتباه پیشنهاد نمی‌شه.
- **بکاپ:** بازگردوندن یه فایل بکاپ خراب یا دستکاری‌شده دیگه نمی‌تونه رم رو پر کنه.
- **تست زنجیره** روی اولین لینک خراب متوقف می‌شه، نه اینکه الکی بقیه رو هم تست کنه.
- **تست سرعت:** دو تا سرور توی یه تست دیگه سعی نمی‌کنن از یه پورت استفاده کنن.

## v0.9.1

### Fixed
- **Windows hotspot actually shares the tunnel now.** On Windows 11 the Hotspot switch turned itself straight back off ("Windows did not accept 'xray0' as the shared connection"), so the feature never worked. sushTun now runs Windows' Mobile Hotspot on the tunnel itself, and phones on it leave from your server's country.
- **A hotspot you had already turned on** is moved onto the tunnel while sharing, then handed back to your normal internet when you switch sharing off or disconnect, instead of being left on with no internet.
- **The Hotspot switch keeps working after the app restarts**, and a crash no longer leaves the hotspot sharing a tunnel that is gone.
- **Hotspot name and password from Settings** are sent to Windows once, not again on every connect.
- sushTun no longer clears Internet Connection Sharing that you set up yourself on other adapters.

<!-- fa -->

### چی درست شده
- **هات‌اسپات ویندوز بالاخره واقعاً تونل رو share می‌کنه.** روی ویندوز ۱۱ تا دکمه‌ی هات‌اسپات رو روشن می‌کردی، فوری خودش خاموش می‌شد و عملاً این قابلیت اصلاً کار نمی‌کرد. حالا sushTun خود هات‌اسپات ویندوز رو مستقیم روی تونل روشن می‌کنه و گوشی‌ای که بهش وصل می‌شه از کشور سرورت می‌زنه بیرون.
- **اگه هات‌اسپات رو خودت از قبل روشن کرده بودی،** موقع share شدن می‌ره روی تونل، و وقتی دکمه رو خاموش کنی یا قطع کنی، برمی‌گرده روی اینترنت معمولی خودت؛ دیگه روشن و بی‌اینترنت ول نمی‌شه.
- **بعد از بستن و باز کردن برنامه هم دکمه‌ی هات‌اسپات درست کار می‌کنه،** و اگه برنامه کرش کنه، هات‌اسپات به یه تونلِ ازکارافتاده وصل نمی‌مونه.
- **اسم و رمز هات‌اسپات از تنظیمات** فقط یه بار به ویندوز داده می‌شه، نه هر بار که وصل می‌شی.
- sushTun دیگه اشتراک‌گذاری اینترنتی (ICS) که خودت روی کارت‌شبکه‌های دیگه تنظیم کردی رو پاک نمی‌کنه.

## v0.9.0

### New
- **Proxy chains.** Put several servers in a row: your traffic goes through the first, then the next, and leaves from the last. The new Chains page draws the path, and Test tells you the round trip and speed of the whole chain, which country you really exit from, and — if it breaks — exactly which link.
- **Exit-country flags.** After a Test or a connect, each server shows the flag of the country it really exits from, not where its address is.
- **Ping like v2rayN.** Delays now match what v2rayN shows. Prefer the first-connection time? Switch it in Settings; hovering a delay shows it either way.
- **Easier updates.** What's new is shown right in the app, in your language — no more GitHub link. On Linux the .deb now downloads, installs and restarts itself, just like on Windows.
- **Help on everything.** Hover any button or option for a short explanation and an example.
- **A first-run tour** shows you where everything is.

### Fixed
- **Switching servers while connected:** picking another server used to change it silently while traffic kept going through the old one. Now sushTun asks you to reconnect and always shows the server actually in use.
- **Linux:** no more "Connected" when the tunnel's routes failed to go in, and the server's route is refreshed when your Wi-Fi changes.
- **Windows hotspot:** the switch no longer turns itself off while the hotspot stays on. A hotspot sushTun started is now turned off with it.
- **macOS:** copy and paste work inside the app.
- **Lots of small fixes:** links copied from Notepad no longer import as nothing, one bad port in a routing rule no longer stops the tunnel, a damaged profile or settings file no longer crashes the app, and more.

<!-- fa -->

### چی اضافه شده
- **زنجیره‌ی پراکسی:** حالا می‌تونی چند تا سرور رو پشت هم بچینی؛ ترافیکت اول از اولی رد می‌شه، بعد دومی، بعد سومی، و از آخری می‌زنه بیرون. تو صفحه‌ی Chains مسیر رو تصویری می‌بینی، و با دکمه‌ی تست می‌فهمی پینگ و سرعت کل زنجیره چقدره، آخرش از کدوم کشور بیرون می‌زنی، و اگه جایی قطعه دقیقاً کدوم حلقه‌ست.
- **پرچم کشور کنار هر سرور:** یه بار Test بزنی یا وصل شی، می‌فهمی سرور واقعاً از کجا خارج می‌شه، نه اینکه آدرسش کجاست. مثلاً سروری که آدرسش تهرانه ولی ترافیکش از برلین درمیاد، پرچم آلمان می‌گیره.
- **پینگ مثل v2rayN:** عددها دیگه با v2rayN قابل مقایسه‌ن. اگه پینگ «اتصال اول» رو می‌خوای، از تنظیمات عوضش کن؛ موس رو روی عدد هم ببری نشونش می‌ده.
- **آپدیت راحت‌تر:** تغییرات هر نسخه رو همین‌جا تو خود برنامه، به زبون خودت می‌بینی — دیگه خبری از لینک گیت‌هاب نیست. روی لینوکس هم مثل ویندوز خودش دانلود می‌کنه، نصب می‌کنه و برنامه رو از نو باز می‌کنه.
- **راهنما روی همه‌چی:** موس رو روی هر دکمه یا گزینه نگه داری، کوتاه می‌گه چی کار می‌کنه و یه مثال هم می‌زنه.
- **تور بار اول:** دفعه‌ی اولی که برنامه رو باز می‌کنی، یه دور سریع نشونت می‌ده هر چیزی کجاست.

### چی درست شده
- **عوض کردن سرور وقتی وصلی:** قبلاً روی یه سرور دیگه کلیک می‌کردی، برنامه بی‌سروصدا عوضش می‌کرد ولی ترافیک هنوز از سرور قبلی می‌رفت. حالا بهت می‌گه باید دوباره وصل شی، و همیشه سروری رو نشون می‌ده که واقعاً داره کار می‌کنه.
- **لینوکس:** اگه مسیرهای تونل نصب نشن، دیگه الکی «وصل شد» نمی‌زنه؛ وقتی هم وای‌فای عوض می‌شه، مسیر سرور درست به‌روز می‌شه.
- **هات‌اسپات ویندوز:** دکمه دیگه خودبه‌خود خاموش نمی‌شه در حالی که هات‌اسپات روشن مونده. هات‌اسپاتی که sushTun روشن کرده، با خودش هم خاموش می‌شه.
- **مک:** کپی و پیست تو برنامه درست شد.
- **کلی باگ ریز:** لینکی که از Notepad کپی شده دیگه خالی وارد نمی‌شه؛ یه پورت اشتباه تو یه قانون روتینگ دیگه کل تونل رو از کار نمی‌اندازه؛ فایل خراب پروفایل یا تنظیمات دیگه برنامه رو نمی‌ترکونه؛ و چند تا مورد دیگه.

## v0.8.1

- Opening a newly installed sushTun while an older one was still running raised the *old* window
  and the new launch disappeared without a word: Settings then showed the previous version number
  and nothing explained why. Every launch now says which version it is, and one that finds a
  different build tells you what is on screen instead of vanishing. Found on macOS, where a login
  item pointing at the old copy kept the new one from ever getting a turn.

<!-- fa -->
- اگر sushTun تازه‌نصب‌شده را باز می‌کردید در حالی که نسخه‌ی قدیمی‌تر هنوز در حال اجرا بود، پنجره‌ی
  *قدیمی* بالا می‌آمد و اجرای جدید بی‌صدا ناپدید می‌شد: تنظیمات هم شماره‌ی نسخه‌ی قبلی را نشان
  می‌داد و هیچ چیز دلیلش را توضیح نمی‌داد. حالا هر اجرا می‌گوید کدام نسخه است، و اگر نسخه‌ی
  دیگری را پیدا کند به‌جای ناپدید شدن به شما می‌گوید چه چیزی روی صفحه است. این مشکل روی macOS
  پیدا شد، جایی که یک مورد ورود خودکار به نسخه‌ی قدیمی اشاره می‌کرد و نسخه‌ی جدید هیچ‌وقت نوبتش نمی‌شد.

## v0.8.0 — macOS

Tested on a real Mac (Apple Silicon, macOS 26) for the first time. Connecting on macOS never
worked before this release.

- Fixed connecting on macOS: tun2socks was started with single-dash flags (`-device`, `-mtu`),
  which its parser reads as bundled short options, so it exited at once with a usage error and
  every connect failed with "TUN device did not appear".
- macOS now uses Xray's own TUN inbound (a `utun` device) instead of the tun2socks bridge: one
  process instead of two, and ~24% less CPU for the same traffic in a measured download. The
  bridge stays as an automatic fallback. Apps with a hard-coded DNS server are now caught by
  the tunnel's DNS rule on macOS too.
- sushTun now runs alongside another VPN on macOS (OpenVPN Connect, WireGuard, …) the way it does
  on Windows: it takes over with four /2 routes, which outrank another VPN's 0/1 + 128/1, instead
  of failing to add its routes and reporting "Connected" with nothing in the tunnel. A connect
  whose traffic still does not enter the tunnel is now reported and undone.
- Fixed Iran-direct sites and the domestic DNS failing on Macs whose Wi-Fi had lost its scoped
  default route (seen after OpenVPN Connect): Xray pins direct traffic to the interface, and
  without that route every such connection failed with "network is unreachable".
- Cmd+Q really quits on macOS. Before, the app menu's Quit was cancelled by the hide-to-tray
  logic, so the window vanished while the root process kept running.
- Enter in the server, subscription and rule editors pressed Cancel on macOS and threw the edit
  away. Save is now the only default button.
- Running sushTun from Desktop, Documents or Downloads: macOS privacy protection keeps the
  administrator copy out of those folders, so nothing appeared after the password. sushTun now
  opens anyway and says to move it (for example to Applications).
- Low-usage mode on macOS sends macOS software updates, App Store downloads and Apple analytics
  around the tunnel (it listed only Windows domains before). iCloud and push stay tunneled.
- Start at login works on macOS (a LaunchAgent; macOS asks for the password at login).
- A crash or power loss while connected no longer leaves the Mac without DNS after a reboot: a
  boot LaunchDaemon restores it, as the scheduled task does on Windows.
- Live throughput is shown on macOS (from Xray's own counters), and the Throughput tool works.
- Battery: while the window is hidden, sushTun no longer polls for processes and the Xray stats
  every two seconds, and reads the log less often.
- The gateway-change repair works on macOS, and a stale tun2socks from a crashed session is
  cleaned up before connecting.
- Backups and exported rule sets are written as the user, not as root.
- The Hotspot button explains that macOS cannot run a Wi-Fi hotspot while on Wi-Fi, and points to
  sharing the local proxy instead.

Windows and Linux keep the connection they had: every change above is behind a platform check,
and the rendered Xray config is byte for byte the one 0.7.1 produced. One Windows fix came out of
the same work:

- Fixed exporting a rule set on Windows, which ended in a traceback: the export was moved onto a
  shared write path that asked for a POSIX-only open flag.

<!-- fa -->
اولین بار است که sushTun روی یک Mac واقعی (Apple Silicon، macOS 26) آزمایش شده است. اتصال روی
macOS تا قبل از این نسخه اصلاً کار نمی‌کرد.

- اتصال روی macOS درست شد: tun2socks با گزینه‌های تک‌خط‌تیره (`-device`، `-mtu`) اجرا می‌شد که
  تجزیه‌گرش آن‌ها را گزینه‌های کوتاه ترکیبی می‌خواند، پس بلافاصله با خطای راهنما بسته می‌شد و هر اتصال
  با پیام «TUN device did not appear» شکست می‌خورد.
- macOS حالا به‌جای پل tun2socks از ورودی TUN خود Xray (دستگاه `utun`) استفاده می‌کند: یک پردازش
  به‌جای دو تا، و در یک دانلود اندازه‌گیری‌شده حدود ۲۴٪ مصرف CPU کمتر برای همان ترافیک. پل
  به‌عنوان جایگزین خودکار باقی می‌ماند. برنامه‌هایی که DNS ثابت خودشان را دارند حالا روی macOS هم
  با قانون DNS تونل گرفته می‌شوند.
- sushTun حالا روی macOS هم مثل Windows کنار یک VPN دیگر (OpenVPN Connect، WireGuard و…) کار
  می‌کند: با چهار مسیر /2 کنترل را به دست می‌گیرد که از 0/1 و 128/1 مربوط به VPN دیگر برترند، به‌جای
  اینکه نتواند مسیرها را اضافه کند و بدون هیچ ترافیکی در تونل «متصل» اعلام کند. اتصالی که ترافیکش
  همچنان وارد تونل نشود حالا گزارش و لغو می‌شود.
- سایت‌های مستقیم ایران و DNS داخلی روی Macهایی که مسیر پیش‌فرض Wi-Fi خود را از دست داده بودند
  (بعد از OpenVPN Connect دیده شد) کار نمی‌کردند؛ درست شد: Xray ترافیک مستقیم را به همان
  رابط سنجاق می‌کند و بدون آن مسیر، هر اتصال با «network is unreachable» شکست می‌خورد.
- Cmd+Q روی macOS واقعاً خارج می‌شود. قبلاً گزینه‌ی Quit منوی برنامه را منطق «پنهان شدن در سینی»
  لغو می‌کرد، پس پنجره ناپدید می‌شد ولی پردازش root همچنان اجرا بود.
- زدن Enter در ویرایشگرهای سرور، اشتراک و قانون روی macOS دکمه‌ی Cancel را فشار می‌داد و ویرایش را
  دور می‌ریخت. حالا Save تنها دکمه‌ی پیش‌فرض است.
- اجرای sushTun از Desktop، Documents یا Downloads: حفاظت حریم خصوصی macOS نسخه‌ی مدیر را از این
  پوشه‌ها بیرون نگه می‌دارد، پس بعد از وارد کردن رمز چیزی ظاهر نمی‌شد. حالا sushTun به هر حال باز
  می‌شود و می‌گوید آن را جابه‌جا کنید (مثلاً به Applications).
- حالت مصرف کم روی macOS به‌روزرسانی‌های نرم‌افزار macOS، دانلودهای App Store و آمار Apple را از
  بیرون تونل می‌فرستد (قبلاً فقط دامنه‌های Windows را فهرست می‌کرد). iCloud و اعلان‌های push در تونل می‌مانند.
- «اجرا هنگام ورود» روی macOS کار می‌کند (با LaunchAgent؛ macOS هنگام ورود رمز می‌خواهد).
- خرابی یا قطع برق در حالت متصل دیگر Mac را بعد از راه‌اندازی دوباره بدون DNS رها نمی‌کند: یک
  LaunchDaemon زمان بوت آن را برمی‌گرداند، همان‌طور که تسک زمان‌بندی‌شده روی Windows این کار را می‌کند.
- سرعت لحظه‌ای روی macOS نشان داده می‌شود (از شمارنده‌های خود Xray) و ابزار Throughput کار می‌کند.
- باتری: وقتی پنجره پنهان است، sushTun دیگر هر دو ثانیه فرایندها و آمار Xray را بررسی نمی‌کند و
  گزارش‌ها را کمتر می‌خواند.
- ترمیم تغییر گیت‌وی روی macOS کار می‌کند، و tun2socks مانده از یک نشست خراب پیش از اتصال پاک می‌شود.
- پشتیبان‌ها و مجموعه‌قانون‌های خروجی‌گرفته‌شده به‌نام کاربر نوشته می‌شوند، نه root.
- دکمه‌ی Hotspot توضیح می‌دهد که macOS هنگام اتصال با Wi-Fi نمی‌تواند هات‌اسپات Wi-Fi بسازد، و به
  اشتراک‌گذاری پروکسی محلی راهنمایی می‌کند.

## v0.7.1

- Fixed the update button on Linux. sushTun runs elevated there, and a root process cannot reach the desktop session, so the release-page button closed the window having opened nothing at all. Links now go out through the session that started sushTun, and one that still cannot be opened is shown in the dialog so it can be copied.

## v0.7.0

- Fixed a deadlock that could take DNS down entirely a few seconds after connecting: Xray had to resolve its own server's hostname through the tunnel it could not open until that name resolved, and every lookup on the machine then failed with "context deadline exceeded". The server's address is now pinned for the resolver in every DNS mode.
- A subscription link pasted into Import is kept as a subscription and refreshed, instead of failing with "No valid profiles found".
- macOS ships as a signed app bundle inside a .dmg, with the usual drag-to-Applications window, instead of a raw Unix executable that Finder showed as a document. An installed bundle keeps its settings in Application Support and updates from the release page.

## v0.6.0

- Added Windows hotspot support: reads current Windows hotspot settings in the background and allows applying changes to Windows.

## v0.5.1

- Fixed Windows installer launch issues via UAC and relaunch after in-app updates.
- Fixed a rare UI segfault and several broken tests in the update dialog.

## v0.5.0


sushTun can now install its own updates, and Windows gets a real installer next to
the portable build. The hotspot on Windows, which never worked, does.

### New: update from inside the app
sushTun could tell you a new version existed; now it can fetch it. The banner's
button opens a window with the release notes and one button that downloads the
new version, checks it against the `SHA256SUMS` now published with every
release, and restarts sushTun on it. Settings → General gained the version
number and a **Check now** button, so you no longer wait up to a day to be told.
- Nothing is written until the download has arrived whole and matched its
  checksum, and the download can be cancelled at any point.
- The portable builds replace their own executable. The Windows installer build
  runs the new installer. A `.deb` install is left to `apt` — overwriting files
  dpkg owns would leave the package inconsistent — and is pointed at the
  release page instead.
- Quitting is what hands over to the new version, so the routes and DNS are put
  back before anything else touches them.

### New: a Windows installer
`sushTun-Setup-<version>.exe` installs sushTun into `Program Files` with a
Start-menu entry, an optional desktop icon and an uninstaller, and keeps
settings and profiles in `%ProgramData%\sushTun` rather than beside the
executable. It packages the one-dir build, so it starts at once instead of
unpacking ~170 MB on every launch. The portable `sushTun-windows.exe` is
unchanged and still published next to it.

### Fixed: the hotspot on Windows
- **Settings → Hotspot did nothing on Windows.** The page was greyed out and said to
  use Windows Settings instead. It now writes the name, password, security and band
  straight into the Mobile hotspot Windows runs, through the same interface its own
  Settings app uses. A field left blank keeps what Windows already has, and Windows
  picks the values up the next time the hotspot starts. Hiding the network and keeping
  devices apart stay Linux-only — Windows has no equivalent.
- **Turning the hotspot on reported failure and moved on too early.** Windows
  PowerShell hands back WinRT async operations with no readable status, so sushTun
  read nothing, called it a failure, and pointed connection sharing at a hotspot that
  had not finished coming up. It now waits for the hotspot to actually be on, and for
  its adapter to appear, before sharing the tunnel with it; if it never comes up,
  gateway mode says so instead of failing quietly.
- The switch no longer invents a password on Windows, which would have silently
  renamed the hotspot's own.


## v0.4.0

Everything new here is optional and off until you turn it on. With all of it off,
sushTun builds exactly the same Xray configuration as 0.3.3 (a test checks this).

### New: one local port, several exit countries
Settings → Multi-exit port gives you a single SOCKS port where the **username picks the
server**: `socks5://de:PASSWORD@127.0.0.1:10809` leaves through the server you named
"de", `nl` through another, while everything else keeps using the main tunnel. A chosen
exit always wins over the routing rules, so an Iranian site opened through an exit still
goes out of that country. UDP is refused on this port, because the username does not
travel with UDP packets and the traffic would silently leave through the wrong server.

### New: port forwarding
Settings → Port forwarding maps a local port to one fixed address, through the tunnel or
directly: reach a machine that only your server can see, or force one destination through
the tunnel whatever the routing says. Each row can be switched off, and can optionally be
shared with other devices on your network.

### New: hotspot settings
Settings → Hotspot now holds the network name, the password (with Show and a button to
make a new one), WPA2 or WPA3, the band, a hidden network, and "keep devices apart".
With the defaults the hotspot starts exactly as before. On Windows the page says that
Windows Settings owns the hotspot.

### New: anti-filter and connection options
- **UDP noise** for Hysteria2 servers: a few random packets before the handshake.
- **TCP Fast Open, Multipath TCP and the congestion algorithm** for the server
  connection. Only algorithms your system really has are offered, because an unavailable
  one makes every connection fail.
- **Post-quantum server check for REALITY** (`pqv` in a share link).

### Fixed
- **xhttp servers that download over a second connection** sent that connection into
  sushTun's own tunnel instead of out to the network. It is now bound like the main one.
- **Changing these settings while connected** said nothing; the window now asks you to
  reconnect, as it already did for MTU and the core options.
- **A local port taken by another program** (a forward or the multi-exit port) stopped
  Xray from starting at all, which took the whole tunnel down. sushTun now starts without
  those ports and says which one was busy.

## v0.3.3

### Fixed: sushTun did not open from the app menu
- **With "Start minimized to the tray" on, no window ever appeared.** The
  setting hid the window on every launch, not only at login, so opening
  sushTun from the menu started it silently in the tray. Now only the launch
  at login stays in the tray, and only when a tray icon is available. Opening
  it yourself always shows the window.
- **Every click started another copy.** Each launch asked for the password
  again and started one more hidden copy, and a second copy quitting could cut
  the first one's tunnel. sushTun now runs only once: opening it again brings
  the running window to the front without asking for the password.

## v0.3.2

### Fixed: the Linux hotspot did not share the tunnel
- **The Hotspot switch did nothing while connected.** It only saved the
  setting for the next connect. It now starts the hotspot at once, and turning
  it off stops it.
- **Phones on the hotspot could send but never got an answer.** NetworkManager
  1.50 and later turn on IP forwarding only for the interfaces they manage, and
  the tunnel is not one of them, so replies coming back from the tunnel were
  dropped. sushTun now turns forwarding on for the tunnel while the hotspot runs.
- **The sidebar showed an empty password** until the hotspot had started once.
  The password is created and shown as soon as the switch is turned on.
- **Phones warned about "weak security".** The hotspot also offered WPA1 and the
  old TKIP cipher. It now uses WPA2 with AES only.
- If the hotspot cannot start, the switch turns back off and says why.

## v0.3.1

### Fixed: Connect and Disconnect did nothing
In 0.3.0 the Connect and Disconnect buttons on the connection card were not
wired to anything after the window was redesigned, so clicking them did
nothing (the tray menu still worked). Both work again, and a new test now
clicks every button in the main window and checks that it does its job, so a
dead button fails the build instead of shipping.

### Fixed: the connection card showed a bare number
The line under the server address ended in the tunnel's internal index (for
example "· 12"), which replaced the network interface name. It shows the
interface name again.

## v0.3.0

### A new main window
sushTun now opens as one window with a sidebar instead of a single scrolling
page: Servers, Subscriptions, Routing, DNS and Activity are pages you switch
between (Ctrl+1…5), and the connection card, the routing mode, the anti-filter
and low-usage toggles and the server filter sit in a toolbar at the top.
The sidebar also lists each enabled subscription with the data it has left,
and carries the hotspot switch and Settings.

### Settings in a System Settings style window
Every setting moved into a window with topics down the side (General,
Anti-filter, Local proxy, Geo data, Startup, Backup, Language) instead of one
long page with an "Advanced" section. Nothing is saved until you press Done,
which validates the configuration exactly as before and keeps the window open
if Xray refuses it.

### The window fits a small screen again
The whole app now fits 820x560, down from 1097px wide. The Routing, DNS,
settings and profile pages scroll instead of forcing the window taller than a
laptop screen, and the Persian layout no longer squeezes rows until they
overlap.

### Persian
- The Vazirmatn font ships with the app, so Persian no longer falls back to a
  font whose taller line box inflated every button and row.
- Data amounts, delays and percentages (for example "22.0 GB" or "84 ms") keep
  their order inside Persian sentences.
- The whole window mirrors properly, including the sidebar and the routing
  button.

### Fixed
- The sidebar's subscription list crashed the app on the second refresh.
- Enter now presses Save in the DNS and Settings dialogs instead of whichever
  button Qt happened to focus first ("Cloudflare", "Update now").
- The "More" menu on the server list raised an error instead of removing
  failed or duplicate servers.
- Screen readers now read the switches, the popup buttons, the window buttons
  and the alert banner's close button; each has a name and a tooltip.
- The connection card no longer shows a stray "—" when nothing is known yet.
- An empty server list now says how to add servers, or that the filter hides
  them all.
- The sidebar keeps Hotspot and Settings at the bottom, without grey boxes
  behind its rows, and every control in the toolbar has the same height.

## v0.2.0

### Fixed: 0.1.13 crashed on start whenever a subscription existed
The server list loaded every `*.json` file in the profiles folder as a server,
including `subscriptions.json` — the per-subscription settings file subscriptions
themselves are stored in. Parsing that as a server profile crashed the app on
startup for anyone with even one subscription configured. The server list now
skips it explicitly.

### Fixed: subscriptions
- **The active server, and its test history, could be lost on every refresh.**
  Refreshing a subscription deleted every one of its old servers and saved the
  newly parsed ones under fresh IDs, so the active pointer (and anything Test
  had recorded) reset each time, even when nothing about the server actually
  changed. A refresh now matches old and new servers by protocol/address/port/ID
  and reuses the old ID when a server reappears, so both survive a normal refresh.
- **A refresh that failed to parse anything deleted the whole server list**
  instead of leaving it alone. An empty or unparseable response no longer
  touches the servers already saved.

### Fixed: importing
- **Importing a raw Xray JSON config lost the WebSocket path/host and the gRPC
  service name**, since the importer never read `wsSettings`/`httpSettings`/
  `grpcSettings`. Both round-trip correctly now.
- **A corrupted `settings.json` (valid JSON, but not an object) stopped the app
  from starting at all.** It's now treated the same as a missing or unreadable
  file: sushTun falls back to defaults instead of failing to launch.

### New: every major Xray protocol and transport
VMess, Trojan, Shadowsocks, and Hysteria2 join VLESS and WireGuard, each with
its own settings (ciphers, obfuscation, port-hopping, and more). Streams also
gained the xhttp and httpupgrade transports, TLS certificate pinning (SHA-256),
and ECH.

### New: a real server table
Sortable columns for delay, transport, subscription, and type, with a name/
address filter. Real-delay and TCP-ping tests run one server or a whole
selection at once, "Use fastest" switches to the quickest responder, share
links and QR codes can be copied straight from the table, and Ctrl+V imports
whatever's on the clipboard.

### New: custom routing rule sets
A "Rule sets" tab alongside the existing Simple bypass toggles: build named
rule sets from domain/IP/port/network/protocol/process conditions, import and
export them in a v2rayN-compatible format (file, clipboard, or a URL —
including a one-click import of Chocolate4U's Iran rule set), and pick the
active set from the main window or the tray's "Routing" submenu. A "Reconnect
now" button appears whenever a change needs one. The bundled geo data
(geosite/geoip) that rules like `geosite:category-ads-all` depend on now has
its own updater, with a source picker and an optional auto-update interval.

### New: DNS control
Route domains your routing sends direct through a separate domestic DNS
resolver, resolve everything else through the tunnel instead of your normal
connection, and reach for parallel queries, serve-stale, or a raw DNS block
override when you need them.

### New: core tuning
Anti-filter splits the TLS handshake into pieces small enough that filtering
can't read it. Multiplexing and traffic sniffing are now configurable, the
local SOCKS proxy's port can be changed and shared with other devices on your
network (with a password), and outbounds can be given a default TLS
fingerprint.

### New: subscriptions, your way
Each subscription now has its own auto-update interval, a name filter (regex)
to keep only the servers you want, and a custom User-Agent — plus an "Update
all" button that refreshes every enabled subscription in one go.

### New: tray, startup, and backup
- A "Servers" submenu on the tray icon switches your active server without
  opening the window.
- sushTun can start automatically at login (Windows, and the `.deb` package
  on Linux) and optionally connect right away, with a delay while the network
  comes up.
- Settings, servers, and subscriptions can be backed up to a zip and restored
  from one.
- sushTun checks for new releases in the background and shows a banner with a
  one-click "copy download link" — it never opens a browser itself, since it
  runs elevated.

### New: a Persian (فارسی) interface
A full right-to-left translation, switchable in Settings. Technical values —
addresses, keys, JSON, anything you'd type exactly — always stay left-to-right
and untranslated, wherever they appear.

### Changed: "Allow insecure" is gone
The bundled Xray build now refuses to start with `allowInsecure` set at all,
so the toggle could only ever produce a server that fails to connect. Pin the
server's certificate (SHA-256) instead, in the profile editor's Advanced
section — the field that "Allow insecure" configs already carried over.

### Changed: portable download names
Downloads are now named `sushTun-windows.exe` / `sushTun-linux` / `sushTun-macos`
instead of `XrayPortable-*`. The portable build keeps settings and profiles next to
the file, so put the new file in the same folder as the old one. The Windows
boot-restore task re-registers itself with the new file on the next Connect.

## v0.1.13

### New: a macOS-style window on Windows and Linux
- The window now has macOS traffic lights: red closes, yellow minimizes, green zooms.
  Hovering over them shows their ×, − and zoom marks, and they turn grey when the window
  is not focused. Drag the title bar to move the window, double-click it to zoom, and
  drag any edge to resize. macOS keeps its own native title bar.
- The red button now closes only the window, as on macOS: the tunnel keeps running and
  the tray icon brings the window back. The first time, a tray message says so. Quit from
  the tray menu or press Ctrl+Q. Where there is no tray icon, closing still quits.
- New shortcuts: Ctrl+W closes the window, Ctrl+M minimizes it, Ctrl+Q quits.
- The theme follows macOS dark mode: its colours and system fonts, segmented tabs, and a
  highlighted state for the Low usage and hotspot toggles, which showed no on/off state
  before.

### Fixed: DNS lookups other than plain addresses hung for seconds
Xray answered only address (A/AAAA) queries itself and passed every other kind
(HTTPS/SVCB, SRV, TXT, PTR) on to the tunnel's own address, where nothing answers.
Each one hung until the resolver gave up, filling the log with
`proxy/dns: failed to dial outbound connection ... i/o timeout` and making browsers
and SRV-based apps (XMPP, some VoIP clients) slow to start a connection. Those
queries are now refused at once, so apps fall back immediately.

### New: share the tunnel over a Wi-Fi hotspot on Linux
"Share via hotspot" was shown on Linux but did nothing: it said "applies on next
connect", and then nothing happened. It is now implemented through NetworkManager.
Checked against a real Intel Wi-Fi card's capabilities; a phone joining end to end
has not been tested yet.

- On connect, sushTun starts a hotspot named **sushTun**. The password is made once,
  kept, and shown in the log, so a phone that joined once rejoins by itself.
- If the Wi-Fi card is already connected as a client (your internet), the hotspot runs
  on a second, virtual interface on the same channel, so the internet stays up. Cards
  that cannot do both at once are refused with a clear message instead.
- Hotspot clients get IPv4 only: the tunnel carries IPv4, and IPv6 would go around it.
- Disconnecting takes the hotspot down before the tunnel, so clients never fall back to
  the unprotected connection.
- If you enable the `ufw` firewall, allow forwarding (`DEFAULT_FORWARD_POLICY="ACCEPT"`
  in `/etc/default/ufw`) or hotspot clients will get no internet.
- The button is disabled on macOS, where sharing is not available yet.

## v0.1.12

### Fixed (Linux: running alongside OpenVPN or other VPNs)
- **sushTun could tunnel itself through another VPN.** It picked "the default route
  with the lowest metric" as the internet connection, and NetworkManager's OpenVPN
  routes (metric 50) beat Wi-Fi's (600). sushTun then reached its server *through* the
  office VPN: slower, dropping whenever that VPN reconnected, and the automatic
  gateway-change repair never matched the adapter again. It now picks the real network
  card and uses a tunnel only when nothing else has a route.
- **DNS silently fell back to other VPNs' servers minutes after connecting.** The tunnel's
  DNS setting was wiped without a trace (NetworkManager suspected, since it adopts `xray0`
  as an external device). sushTun now asks NetworkManager to leave `xray0` alone, and
  checks every 15 seconds that the tunnel's DNS is still in place, restoring it and saying
  so in the log if another program cleared it.
- **The "another VPN" check no longer refuses OpenVPN.** It now blocks only VPNs whose
  routing rules override sushTun's (v2rayN/sing-box). A VPN that just adds a default
  route loses to sushTun's routes and can run alongside it.

### Using an office VPN together with sushTun
sushTun answers all DNS by default (`~.`), so an office VPN's internal names resolve only
if its NetworkManager profile names its domain, for example:

```bash
nmcli connection modify "<office VPN>" ipv4.dns-search "~office.example"
```

Then reconnect that VPN. Names under `office.example` go to the office DNS; everything
else goes through sushTun.

## v0.1.11

### Fixed (macOS — found by code review; still needs testing on a real Mac)
- **The tunnel bridge was likely cut off from Xray.** `tun2socks` was pinned to the
  Wi-Fi/Ethernet card (`-interface en0`), but its only peer is Xray on `127.0.0.1`,
  which a card-pinned connection cannot reach (the same trap proven on Linux).
- **The password step broke on a space in the app's path**, and cancelling the
  prompt left nothing on screen. It now falls back to a limited window, as on Linux.
- (Already fixed in v0.1.10, now covered by a test) network services with spaces in
  their name, like "USB 10/100/1000 LAN", lost their DNS on disconnect.

### Known macOS gaps (not fixed yet)
- No restore after a crash or power-off: the 127.0.0.1 DNS setting survives reboot,
  so there is no internet until sushTun is opened again. Windows has a boot task for this.
- The download is an unsigned, bare binary: Gatekeeper blocks it (right-click → Open,
  or `xattr -d com.apple.quarantine XrayPortable-macos`), and it only runs on Apple
  Silicon (built on `macos-latest`), not Intel Macs.

### New: install on Debian/Ubuntu (`.deb`)
A separate download from the portable binary: `sushtun_0.1.11_amd64.deb`.

- Appears in the app menu as **sushTun** with its icon (also in the dock and Alt-Tab).
- The password prompt reads "sushTun needs your password to change network routes and DNS".
- Starts in about 0.2 s; the portable file unpacks ~170 MB on every launch (2 s warm, 11 s cold).
- Settings and profiles live in `/var/lib/sushtun` (root only), not next to the program.

```bash
sudo apt install ./sushtun_0.1.11_amd64.deb
sudo apt remove sushtun      # or `purge` to delete your settings and profiles too
```

**Moving from the portable build:** disconnect and close the portable app first
(both use the `xray0` device and the same ports), then copy your servers over:

```bash
sudo cp -r /path/to/portable/profiles /path/to/portable/settings.json /var/lib/sushtun/
```

### Fixed
- **Linux: DNS leaked outside the tunnel.** The packaged app started system tools with
  its own bundled libraries on the library path; `resolvectl` loaded the bundled
  `libcrypto`, crashed, and DNS was never moved into the tunnel, so lookups went to the
  ISP unencrypted (and could be filtered). System tools now run with the system's own
  libraries. sushTun also reads the DNS setting back and warns if it did not take.
  Check with `resolvectl status xray0`: it should list DNS server `172.19.0.1`.

## v0.1.10

### Fixed (Linux)
- **The window never opened.** The root relaunch through `pkexec` lost the display,
  so the elevated app died silently. A cancelled password prompt now opens a limited
  window that explains why connecting will fail, instead of nothing.
- **Websites stopped loading once connected** (systemd-resolved): DNS pointed at an
  address resolved cannot reach, so every lookup timed out.
- **DNS was gone after disconnecting**: disconnect erased the servers NetworkManager
  had set, and on systems without systemd-resolved it corrupted `/etc/resolv.conf`.
- **Connecting killed other VPN clients' `xray`** (v2rayN, Nekoray): only sushTun's own
  xray is stopped now.
- Connecting now refuses, with a clear message, while another VPN's tunnel (such as
  v2rayN's `singbox_tun`) is carrying traffic: two full tunnels cannot share the route.
- If Xray fails to start, its own error is shown at once instead of a 30-second
  "TUN did not appear".
