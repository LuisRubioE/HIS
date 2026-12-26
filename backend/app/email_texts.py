"""The emails to members, in their language (User.lang_pref): the password reset, the welcome
and the reminder of a game. Each text of the templates is translated whole, by its English, in the table; English
when a language or a text is missing. The admin's own emails (the SMTP test, the backup) are in
email_utils.py and stay in English. scripts/i18n does not read this file."""

_TEXTS = {
    "es": {
        "Hi {name},": "Hola, {name}:",
        "Hi <strong>{name}</strong>,": "Hola, <strong>{name}</strong>:",
        "Here I Stand – Password Reset": "Here I Stand – Restablecer la contraseña",
        "Reset your password here:": "Restablece tu contraseña aquí:",
        "This link expires in 1 hour.": "Este enlace caduca en 1 hora.",
        "Someone requested a password reset for your account. Click the button below:":
            "Alguien pidió restablecer la contraseña de tu cuenta. Haz clic en el botón:",
        "Reset my password": "Restablecer mi contraseña",
        "This link expires in 1 hour. If you didn't request this, ignore this email.":
            "Este enlace caduca en 1 hora. Si no lo pediste tú, ignora este correo.",
        "Welcome to the IHISF Community Hub": "Te damos la bienvenida al portal de la comunidad IHISF",
        "Great news — your registration request has been approved!": "Buenas noticias: ¡tu solicitud de registro fue aprobada!",
        "Great news — your registration request has been <strong>approved</strong>!":
            "Buenas noticias: ¡tu solicitud de registro fue <strong>aprobada</strong>!",
        "You can now set your password and sign in to the IHISF Community Hub:":
            "Ya puedes crear tu contraseña e iniciar sesión en el portal de la comunidad IHISF:",
        "This link expires in 7 days. If you have any questions, contact an administrator.":
            "Este enlace caduca en 7 días. Si tienes alguna pregunta, contacta con un administrador.",
        "This link expires in 7 days. If you have any questions, please contact an administrator.":
            "Este enlace caduca en 7 días. Si tienes alguna pregunta, contacta con un administrador.",
        "Welcome to the community!": "¡Te damos la bienvenida a la comunidad!",
        "Click the button below to set your password and access the community hub:":
            "Haz clic en el botón para crear tu contraseña y entrar en el portal de la comunidad:",
        "Set my password": "Crear mi contraseña",
        "Your move in {game}": "Te toca en {game}",
        "The table is waiting for you:": "La mesa te está esperando:",
        "Open the game": "Abrir la partida",
        "You asked for this email in the game's notifications; there you can also turn it off, or say until when you are away.":
            "Pediste este correo en las notificaciones de la partida; allí también puedes desactivarlo o decir hasta cuándo estarás fuera.",
    },
    "zh": {
        "Hi {name},": "{name}，你好：",
        "Hi <strong>{name}</strong>,": "<strong>{name}</strong>，你好：",
        "Here I Stand – Password Reset": "Here I Stand – 重置密码",
        "Reset your password here:": "请在此重置密码：",
        "This link expires in 1 hour.": "此链接将在 1 小时后失效。",
        "Someone requested a password reset for your account. Click the button below:":
            "有人申请重置你账号的密码。请点击下面的按钮：",
        "Reset my password": "重置我的密码",
        "This link expires in 1 hour. If you didn't request this, ignore this email.":
            "此链接将在 1 小时后失效。如果不是你本人申请的，请忽略这封邮件。",
        "Welcome to the IHISF Community Hub": "欢迎加入 IHISF 社区",
        "Great news — your registration request has been approved!": "好消息：你的注册申请已通过！",
        "Great news — your registration request has been <strong>approved</strong>!":
            "好消息：你的注册申请<strong>已通过</strong>！",
        "You can now set your password and sign in to the IHISF Community Hub:":
            "现在可以设置密码并登录 IHISF 社区：",
        "This link expires in 7 days. If you have any questions, contact an administrator.":
            "此链接将在 7 天后失效。如有疑问，请联系管理员。",
        "This link expires in 7 days. If you have any questions, please contact an administrator.":
            "此链接将在 7 天后失效。如有疑问，请联系管理员。",
        "Welcome to the community!": "欢迎加入社区！",
        "Click the button below to set your password and access the community hub:":
            "请点击下面的按钮设置密码，进入社区：",
        "Set my password": "设置我的密码",
        "Your move in {game}": "{game}：轮到你了",
        "The table is waiting for you:": "大家正在等你：",
        "Open the game": "打开对局",
        "You asked for this email in the game's notifications; there you can also turn it off, or say until when you are away.":
            "这封邮件是你在对局的通知设置中要求发送的；你也可以在那里关闭它，或说明你将离开到什么时候。",
    },
}


def _texts(lang, name: str):
    """t(English) → that text in `lang`, or the English, with the member's name in it."""
    table = _TEXTS.get(lang) or {}
    return lambda en: table.get(en, en).replace("{name}", name)


def password_reset(display_name: str, reset_url: str, lang=None):
    """(subject, text, html)"""
    t = _texts(lang, display_name)
    subject = t("Here I Stand – Password Reset")
    text = (
        f"{t('Hi {name},')}\n\n"
        f"{t('Reset your password here:')}\n{reset_url}\n\n"
        f"{t('This link expires in 1 hour.')}"
    )
    html = f"""
<html><body style="font-family:Arial,sans-serif;color:#333;max-width:500px;margin:auto">
  <h2 style="color:#8a6820">{subject}</h2>
  <p>{t("Hi <strong>{name}</strong>,")}</p>
  <p>{t("Someone requested a password reset for your account. Click the button below:")}</p>
  <p style="margin:2rem 0">
    <a href="{reset_url}"
       style="background:#8a6820;color:#fff;padding:12px 24px;border-radius:4px;text-decoration:none;font-weight:bold">
      {t("Reset my password")}
    </a>
  </p>
  <p style="color:#999;font-size:0.85rem">
    {t("This link expires in 1 hour. If you didn't request this, ignore this email.")}
  </p>
</body></html>"""
    return subject, text, html


def welcome(display_name: str, set_password_url: str, lang=None):
    """(subject, text, html)"""
    t = _texts(lang, display_name)
    subject = t("Welcome to the IHISF Community Hub")
    text = (
        f"{t('Hi {name},')}\n\n"
        f"{t('Great news — your registration request has been approved!')}\n\n"
        f"{t('You can now set your password and sign in to the IHISF Community Hub:')}\n"
        f"{set_password_url}\n\n"
        f"{t('This link expires in 7 days. If you have any questions, contact an administrator.')}\n\n"
        f"{t('Welcome to the community!')}"
    )
    html = f"""
<html><body style="font-family:Arial,sans-serif;color:#333;max-width:500px;margin:auto">
  <h2 style="color:#8a6820">{subject}</h2>
  <p>{t("Hi <strong>{name}</strong>,")}</p>
  <p>{t("Great news — your registration request has been <strong>approved</strong>!")}</p>
  <p>{t("Click the button below to set your password and access the community hub:")}</p>
  <p style="margin:2rem 0">
    <a href="{set_password_url}"
       style="background:#8a6820;color:#fff;padding:12px 24px;border-radius:4px;text-decoration:none;font-weight:bold">
      {t("Set my password")}
    </a>
  </p>
  <p style="color:#999;font-size:0.85rem">
    {t("This link expires in 7 days. If you have any questions, please contact an administrator.")}
  </p>
  <p>{t("Welcome to the community!")}</p>
</body></html>"""
    return subject, text, html


def your_move(display_name: str, game_name: str, asked: str, url: str, lang=None):
    """(subject, text, html) of the reminder of a game (castle/reminders.py). `asked` is already in their language."""
    from html import escape
    t = _texts(lang, display_name)
    h = _texts(lang, escape(display_name))
    subject = t("Your move in {game}").replace("{game}", game_name).replace("\n", " ").replace("\r", " ")
    why = t("You asked for this email in the game's notifications; there you can also turn it off, or say until when you are away.")
    text = f"{t('Hi {name},')}\n\n{t('The table is waiting for you:')} {asked}\n\n{t('Open the game')}: {url}\n\n{why}"
    html = f"""
<html><body style="font-family:Arial,sans-serif;color:#333;max-width:500px;margin:auto">
  <h2 style="color:#8a6820">{escape(subject)}</h2>
  <p>{h("Hi <strong>{name}</strong>,")}</p>
  <p>{t("The table is waiting for you:")} <strong>{escape(asked)}</strong></p>
  <p style="margin:2rem 0">
    <a href="{escape(url)}"
       style="background:#8a6820;color:#fff;padding:12px 24px;border-radius:4px;text-decoration:none;font-weight:bold">
      {t("Open the game")}
    </a>
  </p>
  <p style="color:#999;font-size:0.85rem">{escape(why)}</p>
</body></html>"""
    return subject, text, html
