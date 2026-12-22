#!/usr/bin/env python3
"""The checks of tests/QUALIFICATION.md that app.py does not make.

qualify.py BUILD_DIRECTORY SCREENSHOT_DIRECTORY CHECK [ARGUMENT ...]

CHECK is install, engine, daily, ublock, bitwarden, upgrade OLD_BUILD or old COMMIT DIRECTORY.
ublock and bitwarden fetch the add-ons from addons.mozilla.org, and bitwarden runs Vaultwarden in
a container of its own."""
import base64
import hmac
from pathlib import Path
import sys
import urllib.error
import urllib.request
from urllib.parse import urlencode
import uuid

HERE = Path(__file__).resolve().parent
CHECK = sys.argv[3] if sys.argv[3:] else None
ARGUMENTS = sys.argv[4:]
# app.py's private session, pages and helpers, without the parts that it runs.
del sys.argv[3:]
exec(compile((HERE / "app.py").read_text().split("\nPARTS = [")[0], str(HERE / "app.py"), "exec"))


def run(*command, **environment):
    return subprocess.run(command, env={**os.environ, **environment}, check=True, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300).stdout


def install(build):
    """Install a build for the temporary user. Return the command that starts it."""
    if not (build / "cmake_install.cmake").exists() or "lib/foxcult" not in (
            build / "cmake_install.cmake").read_text():
        return build / "foxcult"  # Older than installing.
    run("cmake", "--install", str(build), "--prefix", str(data / "installed"))
    return data / "installed/bin/foxcult"


def dark():
    """Give the temporary user the colours that the helpers look for."""
    theme = data / "qtengine.colors"
    theme.write_text(colors(*DARK))
    os.environ["QTENGINE_CONFIG"] = str(data / "qtengine.json")
    (data / "qtengine.json").write_text(json.dumps({"theme": {"colorScheme": str(theme)}}))


def user():
    """The environment of the temporary user."""
    return {"HOME": str(data / "home"), "XDG_DATA_HOME": str(data / "share"),
            "TMPDIR": str(data / "tmp")}


def foxcult(*command, environment={}):
    return session.session(command=list(command), app_id="foxcult", shots=SHOTS,
                           environment={**user(), **environment})


def passed(text):
    print(f"PASS {text}", flush=True)


def large():
    """Make the window large enough for add-ons' pages. The places to click depend on it."""
    session.sway('[app_id="foxcult"] resize set 1200 800, move absolute position 0 0')
    time.sleep(2)


def quit_foxcult(browser):
    session.sway('[app_id="foxcult"] kill')
    wait("shutdown", lambda: browser.poll() is not None and not browsers(program()))


def program():
    installed = data / "installed/lib/foxcult/foxcult-browser"
    return installed if installed.exists() else BUILD / "foxcult-browser"


PAGES["/signin"] = (
    "<title>signin</title><body style='background:#574177'><form>"
    "<input id=user autocomplete=username style='position:fixed;left:100px;top:100px;width:200px;"
    "height:30px'><input id=secret type=password style='position:fixed;left:100px;top:150px;"
    "width:200px;height:30px'></form><script>setInterval(() => document.title = "
    "`signin ${user.value} ${secret.value}`, 200)</script>")
PAGES["/ads"] = (
    "<title>ads</title><body style='background:#574177'><script>const check = () => "
    "fetch('/ads/banner.js?' + Math.random()).then(() => document.title = 'loaded', "
    "() => document.title = 'blocked'); check(); onclick = check</script>")
PAGES["/ads/banner.js"] = ""
PAGES["/webgl"] = (
    "<script>const gl = document.createElement('canvas').getContext('webgl2');"
    "const info = gl?.getExtension('WEBGL_debug_renderer_info');"
    "document.title = gl ? 'webgl ' + gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL "
    ": gl.RENDERER) : 'no webgl'</script>")
# Writes what Gecko says about its graphics, which no page can read.
PROBE = """const { setTimeout } = ChromeUtils.importESModule("resource://gre/modules/Timer.sys.mjs");
setTimeout(() => {
  try {
    const info = Cc["@mozilla.org/gfx/info;1"].getService(Ci.nsIGfxInfo);
    const window = Services.wm.getMostRecentWindow("embedlite:browser");
    console.error("graphics " + JSON.stringify({
      compositor: window.windowUtils.layerManagerType, adapter: info.adapterDescription,
      driver: info.adapterDriver }));
  } catch (error) {
    console.error("graphics failed " + error);
  }
}, 3000);
"""


def install_check():
    command = install(BUILD)
    prefix = data / "installed"
    entry = prefix / "share/applications/foxcult.desktop"
    if shutil.which("desktop-file-validate"):
        run("desktop-file-validate", str(entry))
    build = str(BUILD)
    with foxcult(command) as browser:
        first_tab()
        pid, = browsers(program())
        mapped = Path(f"/proc/{pid}/maps").read_text()
        assert str(prefix / "lib/foxcult/engine/libxul.so") in mapped and build not in mapped
        visit("/login?user=first")
        title("login user=first")
        pixels("first-start")
        quit_foxcult(browser)
    passed("a clean install starts from its command, with its own engine")
    for start in ("first", "second"):
        with foxcult("gio", "launch", str(entry)):
            title("login user=first", 60)
            visit("/who")
            title("who user=first")
            pixels(f"entry-{start}")
            back()
            title("login user=first")
            session.sway('[app_id="foxcult"] kill')
            wait("shutdown", lambda: not browsers(program()))
        passed(f"the {start} start from the desktop entry reopens the tab and its login")


def engine():
    command = install(BUILD)
    folder = data / "installed/lib/foxcult/engine"
    with foxcult(command) as browser:
        first_tab()
        for name in ("Work", "Personal"):
            space(name)
            title("")
            visit(f"/login?user={name}")
            title(f"login user={name}")
        quit_foxcult(browser)
    inis = [folder / "platform.ini", folder / "application.ini"]
    original = {file: file.read_text() for file in inis if file.exists()}
    built = re.search(r"BuildID=(\d+)", original[inis[0]])[1]
    for age, other in (("newer", "20990101000000"), ("older", "20200101000000")):
        for file, text in original.items():
            file.write_text(text.replace(built, other))
        with foxcult(command) as launcher:
            wait("the problem window", lambda: windows())
            time.sleep(1)
            said = session.log.read_text()
            assert f"built for engine {built}, but found {other}" in said, said
            assert "cmake --install" in said and launcher.poll() is None, said
            pixels(f"{age}-engine")
        print(said.strip())
        passed(f"with a{'n' if age == 'older' else ''} {age} engine, a window says so and how to "
               "repair it, and nothing starts")
        # What the launcher would start once Foxcult had been built for that engine.
        with foxcult(program(), environment={"GRE_HOME": str(folder),
                                             "BUILD_GRE_HOME": str(folder)}) as browser:
            title("login user=Personal", 60)
            space("Work")
            title("login user=Work")
            visit("/who")
            title("who user=Work")
            back()
            title("login user=Work")
            space("Personal")
            title("login user=Personal")
            quit_foxcult(browser)
        passed(f"the profile's tabs and logins survive an engine with a{'n' if age == 'older' else ''} "
               f"{age} build ID")
    for file, text in original.items():
        file.write_text(text)
    with foxcult(command) as browser:
        title("login user=Personal", 60)
        quit_foxcult(browser)
    passed("and they are still there with the engine that Foxcult was built for")


def daily():
    """Sound, graphics, certificates, a refused question and fullscreen, before and after a restart."""
    command = install(BUILD)
    chrome = data / "installed/lib/foxcult/engine/chrome/foxcult"
    (chrome / "Probe.sys.mjs").write_text(PROBE)
    with (chrome / "foxcult.manifest").open("a") as manifest:
        manifest.write("category embedlite-window-module foxcult-probe "
                       "chrome://foxcult/content/Probe.sys.mjs\n")
    folder = data / "certificates"
    folder.mkdir()
    own = certificate(folder, "localhost")
    secure = ThreadingHTTPServer(("127.0.0.1", 0), SecureServer)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(own)
    secure.socket = context.wrap_socket(secure.socket, server_side=True)
    threading.Thread(target=secure.serve_forever, daemon=True).start()

    def sound_button(muted):
        at = pixels("sound")
        for x in range(762, 778):
            for y in range(tab(0)[1] - 12, tab(0)[1] + 13):
                red, green, _ = at(x, y)
                if (red if muted else green) - (green if muted else red) > 60:
                    return x, y

    for start in ("first start", "after a restart"):
        with foxcult(command) as browser, sound_card():
            if start == "first start":
                first_tab()
            else:
                titled("(webgl .*|no webgl) — Foxcult")
            visit("/sound")
            title("sound")
            click(300, 300)
            title("playing")
            button = wait("the tab's note", lambda: sound_button(False), 10)
            wait("sound", heard)
            click(*button)
            wait("silence", lambda: not heard())
            click(*wait("the muted note", lambda: sound_button(True), 10))
            wait("sound again", heard)
            click(300, 300)
            title("quiet")
            passed(f"{start}: a playing tab shows its note, which mutes and unmutes it")

            visit("/where")
            title("where")
            click(300, 300)
            asked()
            pixels("location")
            answer(NO)
            title("location refused")
            passed(f"{start}: a location question can be refused, and the page is told")

            go(f"https://localhost:{secure.server_port}/who")
            warned()
            pixels("certificate")
            keys("-k", "Return")  # Go back has the focus.
            title("where")
            passed(f"{start}: a certificate that no one vouches for gets a warning, and Go back")

            visit("/fill")
            title("small 600x480")
            click(300, 300)
            title("full 1200x800")
            assert windows()[0]["fullscreen_mode"] == 1
            time.sleep(1)
            pixels("fullscreen")
            keys("-k", "Escape")
            title("small 600x480")
            assert windows()[0]["fullscreen_mode"] == 0
            passed(f"{start}: a page fills the screen, and Escape brings it back")

            visit("/webgl")
            drawn = titled("(webgl .*|no webgl) — Foxcult")
            said = wait("what Gecko says", lambda: re.search(r'graphics (failed|\{).*', session.log.read_text()))
            print(f"     the page: {drawn}\n     Gecko: {said[0].rstrip(chr(34)).replace(chr(92), str())}")
            opened = {}
            for pid in [browser.pid, *descendants(browser.pid)]:
                with contextlib.suppress(OSError):
                    nodes = {os.readlink(link) for link in Path(f"/proc/{pid}/fd").iterdir()}
                    if nodes := {node for node in nodes if node.startswith(("/dev/dri", "/dev/nvidia"))}:
                        opened[f"{pid} {Path(os.readlink(f'/proc/{pid}/exe')).name}"] = sorted(nodes)
            print(f"     graphics devices held open: {opened}")
            quit_foxcult(browser)


def ublock():
    command = install(BUILD)

    def popup():
        click(975, 20)
        wait("popup", lambda: not near(pixels("popup")(900, 250), (0x57, 0x41, 0x77)))
        time.sleep(3)

    def closes():
        keys("-k", "Escape")
        wait("closed popup", lambda: near(pixels("popup-closed")(900, 250), (0x57, 0x41, 0x77)))

    def blocks(start):
        visit("/ads")
        title("blocked")
        time.sleep(2)
        pixels(f"ublock-count-{start}")
        popup()
        pixels(f"ublock-popup-{start}")
        closes()
        click(400, 400)  # The page has the keyboard again.
        title("blocked")

    with foxcult(command) as browser:
        first_tab()
        large()
        add_from_mozilla("ublock-origin", 495)
        time.sleep(20)  # It fetches its lists.
        visit("/ads")
        title("loaded")
        popup()
        closes()
        popup()
        click(937, 379)  # Its dashboard.
        time.sleep(5)
        click(277, 59)  # My filters
        time.sleep(3)
        click(400, 500)
        keys("/ads/banner.js")
        time.sleep(1)
        click(76, 109)  # Apply changes
        time.sleep(3)
        close_tab()
        title("loaded")
        click(400, 400)
        title("blocked")
        blocks("first-start")
        passed("first start: uBlock Origin from Mozilla's site blocks by a filter of one's own, "
               "shows its count, and its popup closes with Escape")
        quit_foxcult(browser)
    with foxcult(command) as browser:
        titled("(blocked|loaded|ads) — Foxcult")
        large()
        time.sleep(5)
        blocks("restart")
        passed("after a restart: the filter still blocks, the count shows and the popup closes")
        quit_foxcult(browser)


def add_from_mozilla(name, height):
    """Add an add-on from its page on Mozilla's site, whose question has Add at this height."""
    go(f"https://addons.mozilla.org/firefox/addon/{name}/")
    wait("Add to Firefox", lambda: near(pixels("amo")(480, 223), (0x00, 0x60, 0xDF)), 60)
    time.sleep(3)
    click(691, 223)
    wait("add-on question", lambda: on_button(pixels("add-on")(670, height)), 60)
    time.sleep(1.5)  # Add ignores clicks at first.
    click(697, height)
    time.sleep(3)


def bitwarden():
    command = install(BUILD)
    filled = f"signin {LOGIN[0]} {LOGIN[1]}"

    def popup():
        click(975, 20)
        time.sleep(8)

    def shortcut_fills(address):
        visit(address)
        title("signin")
        time.sleep(3)
        click(200, 158)
        keys("-M", "ctrl", "-M", "shift", "l", "-m", "shift", "-m", "ctrl")
        title(filled)

    def fills(start):
        visit("/signin?button")
        title("signin")
        time.sleep(3)
        popup()
        pixels(f"bitwarden-popup-{start}")
        click(600, 419)  # The suggestion for this page.
        title(filled)
        pixels(f"bitwarden-filled-{start}")
        passed(f"{start}: Bitwarden fills the login by its button")
        shortcut_fills("/signin?keys")
        passed(f"{start}: Ctrl+Shift+L fills it")
        visit("/signin?menu")
        title("signin")
        time.sleep(3)
        click(200, 158, right=True)
        time.sleep(2)
        click(260, 321)  # Bitwarden
        time.sleep(1.5)
        click(470, 321)  # Autofill login
        time.sleep(1.5)
        pixels(f"bitwarden-menu-{start}")
        click(690, 321)  # The login
        title(filled)
        passed(f"{start}: the page's menu fills it")
        popup()
        keys("-k", "Escape")
        time.sleep(1)
        pixels(f"bitwarden-closed-{start}")
        click(200, 108)
        keys("x")
        titled(f"signin x?{LOGIN[0]}x? {LOGIN[1]} — Foxcult")
        passed(f"{start}: its popup closes with Escape, and the page takes typing again")

    with vaultwarden() as vault:
        with foxcult(command) as browser:
            first_tab()
            large()
            add_from_mozilla("bitwarden-password-manager", 508)
            time.sleep(15)
            close_tab()  # Its welcome page.
            time.sleep(2)
            popup()
            click(723, 565)  # Skip
            time.sleep(4)
            click(723, 451)  # Log in
            time.sleep(4)
            click(753, 614)  # Accessing: bitwarden.com
            time.sleep(2)
            click(773, 575)  # self-hosted
            time.sleep(2)
            click(722, 446)
            keys(vault)
            time.sleep(1)
            click(540, 600)  # Save
            time.sleep(4)
            click(722, 208)
            keys(MAIL, "-k", "Return")
            time.sleep(4)
            keys(MASTER, "-k", "Return")
            time.sleep(15)
            pixels("bitwarden-vault")
            keys("-k", "Escape")
            fills("first start")
            quit_foxcult(browser)
        with foxcult(command) as browser:
            titled("signin.*Foxcult")
            large()
            time.sleep(10)
            popup()
            pixels("bitwarden-after-restart")
            keys(MASTER, "-k", "Return")  # Locked by the restart.
            time.sleep(10)
            pixels("bitwarden-unlocked")
            keys("-k", "Escape")
            fills("after a restart")
            quit_foxcult(browser)


MAIL, MASTER = "fox@example.com", "made-up master password 78"
LOGIN = ("made-up-user", "made-up-password-78")


def cipher_text(data, key):
    """Encrypt as Bitwarden's clients do: AES-256-CBC, then HMAC-SHA256 over the IV and result."""
    iv = os.urandom(16)
    secret = subprocess.run(["openssl", "enc", "-aes-256-cbc", "-K", key[:32].hex(), "-iv", iv.hex()],
                            input=data, check=True, capture_output=True).stdout
    mac = hmac.digest(key[32:], iv + secret, "sha256")
    return "2." + "|".join(base64.b64encode(part).decode() for part in (iv, secret, mac))


def trusting(authority):
    context = ssl.create_default_context(cafile=authority)
    context.verify_flags &= ~ssl.VERIFY_X509_STRICT  # The throwaway authority names no key usage.
    return context


def fill_vault(server, authority):
    """Register the made-up account and save one login for the test page, as a client would."""
    def post(path, body, headers):
        request = urllib.request.Request(server + path, data=body, headers=headers)
        try:
            answer = urllib.request.urlopen(request, context=trusting(authority), timeout=20)
        except urllib.error.HTTPError as error:
            raise SystemExit(f"FAIL {path}: {error.code} {error.read()[:600]}") from None
        with answer:
            text = answer.read().decode()
            return json.loads(text) if text.startswith(("{", '"')) else text
    def derive(secret, salt, rounds):
        return hashlib.pbkdf2_hmac("sha256", secret, salt, rounds, 32)
    master = derive(MASTER.encode(), MAIL.encode(), 600000)
    proof = base64.b64encode(derive(master, MASTER.encode(), 1)).decode()
    stretched = b"".join(hmac.digest(master, use + b"\x01", "sha256") for use in (b"enc", b"mac"))
    key = os.urandom(64)
    private = subprocess.run(["openssl", "genpkey", "-algorithm", "RSA", "-outform", "DER"],
                             check=True, capture_output=True).stdout
    public = subprocess.run(["openssl", "pkey", "-inform", "DER", "-pubout", "-outform", "DER"],
                            input=private, check=True, capture_output=True).stdout
    kind = {"Content-Type": "application/json"}
    verified = post("/identity/accounts/register/send-verification-email",
                    json.dumps({"email": MAIL, "name": "Fox"}).encode(), kind)
    post("/identity/accounts/register/finish", json.dumps({
        "email": MAIL, "emailVerificationToken": verified, "masterPasswordHash": proof, "kdf": 0,
        "kdfIterations": 600000, "userSymmetricKey": cipher_text(key, stretched),
        "userAsymmetricKeys": {"publicKey": base64.b64encode(public).decode(),
                               "encryptedPrivateKey": cipher_text(private, key)}}).encode(), kind)
    token = post("/identity/connect/token", urlencode({
        "grant_type": "password", "username": MAIL, "password": proof, "scope": "api offline_access",
        "client_id": "web", "deviceType": "9", "deviceName": "qualify",
        "deviceIdentifier": str(uuid.uuid4())}).encode(),
        {"Content-Type": "application/x-www-form-urlencoded"})["access_token"]
    text = lambda value: cipher_text(value.encode(), key)  # noqa: E731
    user_id = json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "=="))["sub"]
    post("/api/ciphers", json.dumps({"encryptedFor": user_id, "type": 1, "name": text("Test page"), "favorite": False,
                                     "login": {
        "username": text(LOGIN[0]), "password": text(LOGIN[1]),
        "uris": [{"uri": text(f"{site}/signin"), "match": None}]}}).encode(),
        {**kind, "Authorization": f"Bearer {token}"})


@contextlib.contextmanager
def vaultwarden():
    """A throwaway Vaultwarden on 127.0.0.1, whose certificate only this profile trusts."""
    folder = data / "vault"
    folder.mkdir()
    authority = certificate(folder, "Test authority", authority=True)
    own = certificate(folder, "localhost", issuer=authority)
    database = profile / ".mozilla"
    database.mkdir(mode=0o700, parents=True, exist_ok=True)
    for private in (profile.parent, profile):
        private.chmod(0o700)
    for command in (["-N", "--empty-password"],
                    ["-A", "-n", "qualify", "-t", "C,,", "-i", f"{authority}.crt"]):
        run("certutil", *command, "-d", f"sql:{database}")
    name = f"foxcult-qualify-{os.getpid()}"
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    server = f"https://localhost:{port}"
    run("docker", "run", "-d", "--rm", "--name", name, "--tmpfs", "/data",
        "-p", f"127.0.0.1:{port}:80", "-v", f"{folder}:/certs:ro", "-e", f"DOMAIN={server}",
        "-e", f'ROCKET_TLS={{certs="/certs/{own.name}.crt",key="/certs/{own.name}"}}',
        "vaultwarden/server:latest")
    try:
        def alive():
            with contextlib.suppress(OSError):
                return urllib.request.urlopen(f"{server}/alive", timeout=2,
                                              context=trusting(f"{authority}.crt"))
        end = time.monotonic() + 30
        while not alive():
            assert time.monotonic() < end, run("docker", "logs", "--tail", "5", name)
            time.sleep(0.3)
        print(run("docker", "exec", name, "/vaultwarden", "--version").splitlines()[0])
        fill_vault(server, f"{authority}.crt")
        yield server
    finally:
        run("docker", "rm", "-f", name)


def old(commit, folder):
    """Build an older commit against today's libxul with that commit's own engine modules."""
    source, engine_folder = folder / "source", folder / "gecko"
    source.mkdir(parents=True)
    engine_folder.mkdir()
    archive = subprocess.run(["git", "-C", str(HERE.parent), "archive", commit], check=True,
                             capture_output=True).stdout
    subprocess.run(["tar", "-x", "-C", str(source)], input=archive, check=True)
    built = Path(re.search(r"^FOXCULT_GECKO:\w+=(.+)$", (BUILD / "CMakeCache.txt").read_text(), re.M)[1])
    run("cp", "-a", "--reflink=auto", str(built / "engine"), str(engine_folder / "engine"))
    for name in ("obj", "view"):
        (engine_folder / name).symlink_to((built / name).resolve())
    modules = engine_folder / "engine/chrome/foxcult"
    for file in (HERE / "gecko/extensions").iterdir():
        (modules / file.name).unlink()
    for file in (source / "tests/gecko/extensions").iterdir():
        shutil.copy(file, modules)
    run("cmake", "-S", str(source), "-B", str(folder / "build"), f"-DFOXCULT_GECKO={engine_folder}")
    run("cmake", "--build", str(folder / "build"), "-j6")
    print(f"Built {commit} in {folder / 'build'}")


def upgrade():
    older = Path(ARGUMENTS[0]).resolve()
    source = Path(re.search(r"^CMAKE_HOME_DIRECTORY:\w+=(.+)$",
                            (older / "CMakeCache.txt").read_text(), re.M)[1])
    remaps = (source / "src/Shortcuts.qml").exists()
    # Where a tab's menu had Add to Essentials.
    add = 5 if "Show beside current tab" in (source / "src/Browser.qml").read_text() else 3
    command = install(older)
    for made in (profile.parent, profile):
        made.mkdir(mode=0o700)
    allow_unsigned()  # For the test add-on, which stands for any add-on that has to stay.

    def ready():
        titled(".*Foxcult")
        time.sleep(5)

    def close(browser):
        session.sway('[app_id="foxcult"] kill')
        wait("shutdown", lambda: browser.poll() is not None)
        time.sleep(1)

    def saved():
        return json.loads((profile / "session.json").read_text())

    def open_tab():
        """With the old build's key for it, or with the one that the user chose."""
        keys("-M", "ctrl", *(("-M", "shift", "k", "-m", "shift") if remaps else ("t",)), "-m", "ctrl")
        title("")

    def everything(where):
        kept = saved()
        assert [entry["name"] for entry in kept["spaces"]] == ["Work", "Personal", "Third"], kept
        assert [entry["name"] for entry in kept["essentials"]] == ["Account"], kept
        if remaps:
            assert kept.get("shortcuts") == {"newTab": ["Ctrl+Shift+K"]}, kept
        pixels(f"{where}-start")
        for name in ("Work", "Personal", "Third"):
            space(name)
            time.sleep(1)
            visit("/who")
            title(f"who user={name}")
        passed(f"{where}: three Spaces, each with its own login")
        space("Work")
        time.sleep(1)
        open_tab()  # Beside the Essential's own tab, which keeps its page.
        visit("/plain")
        title("add-on 1")
        passed(f"{where}: the add-on runs")
        close_tab()
        time.sleep(1)
        open_tab()
        click(618, 58)
        title("who user=Work")
        pixels(f"{where}-essential")
        passed(f"{where}: the Essential opens with the Space's login")
        if remaps:
            passed(f"{where}: the changed shortcut opens a tab")

    with foxcult(command) as browser:
        ready()
        for name in ("Work", "Personal"):
            space(name)
            title("")
            visit(f"/login?user={name}")
            title(f"login user={name}")
        new_space("Third")
        visit("/login?user=Third")
        title("login user=Third")
        space("Work")
        time.sleep(1)
        visit("/who")
        title("who user=Work")
        tab_menu(0, add)
        time.sleep(1)
        keys("Account", "-k", "Return")
        ESSENTIALS.append("Account")
        time.sleep(1)
        add_addon()
        if remaps:
            tool(10)
            time.sleep(1)
            click(395, 77)  # New tab.
            keys("-M", "ctrl", "-M", "shift", "k", "-m", "shift", "-m", "ctrl")
            time.sleep(1)
            keys("-k", "Escape")
        time.sleep(1)
        pixels("old-set-up")
        close(browser)
    before = saved()

    command = install(BUILD)  # Over the older installation, if that build could install itself.
    with foxcult(command) as browser:
        ready()
        everything("upgrade")
        # What only the present build knows, to see what going back does with it.
        click(700, below(58), right=True)
        time.sleep(0.5)
        click(700, below(58) + 15)  # Save layout…
        time.sleep(1)
        keys("Morning", "-k", "Return")
        time.sleep(1)
        subprocess.run([command, f"{site}/who?n=rule"], env=session.env, check=True, timeout=30)
        time.sleep(3)  # The picker answers nothing at first.
        keys("-k", "Down", "-k", "Tab", "-k", "space")
        time.sleep(0.5)
        keys("-k", "Return")
        wait("the rule", lambda: saved().get("rules"))
        close(browser)
    with foxcult(command) as browser:
        ready()
        everything("upgrade, after a restart")
        close(browser)
    newest = saved()
    print(f"     session.json keys of the older build: {sorted(before)}\n"
          f"     and of the present one: {sorted(newest)}")

    command = install(older)
    with foxcult(command) as browser:
        ready()
        everything("rollback")
        close(browser)
    with foxcult(command) as browser:
        ready()
        everything("rollback, after a restart")
        close(browser)
    back_again = saved()
    print(f"     keys after the older build saved: {sorted(back_again)}\n"
          f"     lost: {sorted(set(newest) - set(back_again))}")
    spaces_lost = {key for before_, after_ in zip(newest['spaces'], back_again['spaces'])
                   for key in before_ if key not in after_}
    print(f"     lost from the Spaces: {sorted(spaces_lost)}")


if __name__ == "__main__":
    tempfile.tempdir = "/var/tmp"  # /tmp is in memory.
    if CHECK == "old":
        old(ARGUMENTS[0], Path(ARGUMENTS[1]).resolve())
        raise SystemExit
    if SHOTS:
        SHOTS.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    site = f"http://127.0.0.1:{server.server_port}"
    with tempfile.TemporaryDirectory(prefix="foxcult-qualify-") as scratch:
        data = Path(scratch)
        (data / "tmp").mkdir()
        (data / "share").mkdir()
        dark()
        firefox = data / "home/.mozilla/firefox/test.default"
        firefox.mkdir(parents=True)
        (firefox / "prefs.js").write_text('user_pref("test", 1);\n')
        (firefox.parent / "profiles.ini").write_text("[Profile0]\nPath=test.default\n")
        untouched = tree(data / "home/.mozilla")
        profile = data / "share/foxcult/profile"
        {"install": install_check, "engine": engine, "daily": daily, "ublock": ublock,
         "bitwarden": bitwarden, "upgrade": upgrade}[CHECK]()
        assert tree(data / "home/.mozilla") == untouched
        passed("the Firefox profile in the same home is byte for byte the same")
