/**
 * @OnlyCurrentDoc
 * Limits this script to THIS spreadsheet only (not your other Google Sheets).
 */

/**
 * Job Scout - approvals (runs inside your Google Sheet).
 *
 * Permissions it asks for, and why:
 *   - This spreadsheet only: read and update the Outreach tab.
 *   - Send email as you: only the emails you approve. It cannot read, search or delete your email.
 *   - Connect to an external service: Telegram and Gemini.
 *   - Run when you are not present: checks Telegram every minute.
 *
 * Every minute it checks Telegram for your taps and replies:
 *   ✅ Approve -> sends the email from your Gmail (if there is an email address) and gives you the
 *                LinkedIn note ready to paste on the person's profile.
 *   ✏️ Change  -> asks what to change; your reply is rewritten by Gemini and sent back for approval.
 *                Start your reply with "note:" or "email:" to set the exact text yourself.
 *   ❌ Skip    -> nothing is sent.
 * Nothing is ever sent without your ✅.
 *
 * Setup: Project Settings -> Script properties: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, GEMINI_API_KEY.
 * Then run the function "setup" once and allow access.
 */

var TAB = 'Outreach';

var PROFILE = [
  'Name: Anuptha. Based in Bangalore, India. Senior Product Manager, 11 years in tech (6+ in product).',
  'Approach: finds the right problem before choosing the solution, AI or not; designs where humans stay',
  'in the loop and how quality is tested and measured; prototypes hands-on with Claude Code, Cursor, Kiro.',
  'Nielsen Sports (Senior PM, Jun 2024 - present):',
  '- Led an LLM-powered Speech AI platform: broadcast analysis from 60+ minutes to under 5;',
  '  20 analysts down to 3 auditors (85% less effort); 97% targeted brand detection accuracy;',
  '  multilingual expansion added US$350K revenue.',
  '- Worked with global analyst teams during rollout to fit AI into daily operations.',
  '- Computer vision pipeline across 2,500 URLs/day: 68 analysts down to 20; vendor errors 30% to 15%,',
  '  internal AI errors 40% to 18%.',
  '- Leading the rebuild of a 20-year-old platform with agentic workflows toward a 95% automation target (in progress).',
  'Halodoc (Associate PM, 2021-2022): AI-driven homepage personalization lifted homepage-to-service',
  'conversion from 16% to 44%; in-app nudges platform with 65% click-through, 22% fewer support tickets.',
  'LifeCell (PM, 2020-2021): 0-to-1 digital self-enrollment, 20% less sales effort, 60% fewer support tickets,',
  '8% more cross-sell revenue.',
  'Earlier: business analyst (MediBuddy, 70+ enterprise clients) and software engineer (2015-2018).'
].join('\n');

// ---------- setup ----------

function onOpen() {
  SpreadsheetApp.getUi().createMenu('Job Scout')
    .addItem('Set up approvals', 'setup')
    .addItem('Check Telegram now', 'poll')
    .addToUi();
}

function setup() {
  var p = props_();
  ['TELEGRAM_BOT_TOKEN', 'TELEGRAM_CHAT_ID', 'GEMINI_API_KEY'].forEach(function (k) {
    if (!p[k]) throw new Error('Missing script property ' + k + ' (Project Settings -> Script properties).');
  });
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (t.getHandlerFunction() === 'poll') ScriptApp.deleteTrigger(t);
  });
  ScriptApp.newTrigger('poll').timeBased().everyMinutes(1).create();
  // Ask for the "send email" permission now, during setup, not later. (Sending only; no reading.)
  MailApp.getRemainingDailyQuota();
  var res = telegram_('sendMessage', {chat_id: chatId_(), parse_mode: 'HTML',
    text: '<b>Approvals are connected.</b>\nTap ✅ ✏️ ❌ under any draft and I will act within about a minute.'});
  if (!res.ok) {
    var why = res.description || 'no reply from Telegram';
    var hint = /Not Found|Unauthorized/.test(why) ? 'The TELEGRAM_BOT_TOKEN value is wrong. Copy it again from BotFather (tap the token once).'
      : /chat not found/.test(why) ? 'The TELEGRAM_CHAT_ID is wrong, or you have not pressed Start in your bot yet.'
      : /bot can't send messages to the bot/.test(why) ? 'TELEGRAM_CHAT_ID is the bot\'s number. Use your own Id from @userinfobot.'
      : 'Check both Telegram values in Script properties.';
    throw new Error('Telegram said: "' + why + '". ' + hint);
  }
  Logger.log('All set: Telegram message sent, checking every minute.');
}

/** Run this if something seems wrong: it checks each setting and says what to fix. */
function checkSettings() {
  var p = props_();
  var token = String(p.TELEGRAM_BOT_TOKEN || '');
  Logger.log('TELEGRAM_BOT_TOKEN: ' + (token ? token.length + ' characters, looks right: ' + /\d{6,}:[A-Za-z0-9_-]{20,}/.test(token) : 'MISSING'));
  Logger.log('TELEGRAM_CHAT_ID: ' + (p.TELEGRAM_CHAT_ID ? 'digits only: ' + /^-?\d+$/.test(String(p.TELEGRAM_CHAT_ID).trim()) : 'MISSING'));
  Logger.log('GEMINI_API_KEY: ' + (p.GEMINI_API_KEY ? String(p.GEMINI_API_KEY).trim().length + ' characters' : 'MISSING'));
  var me = telegram_('getMe', {});
  Logger.log('Telegram bot: ' + (me.ok ? '@' + me.result.username + ' (token works)' : 'token rejected: ' + me.description));
  Logger.log('Script properties seen: ' + Object.keys(p).join(', '));
}

// ---------- main loop (every minute) ----------

function poll() {
  var lock = LockService.getScriptLock();
  if (!lock.tryLock(5000)) return;
  try {
    var store = PropertiesService.getScriptProperties();
    var p = props_();
    var offset = Number(store.getProperty('OFFSET') || 0);
    var res = telegram_('getUpdates', {offset: offset, timeout: 0, allowed_updates: ['message', 'callback_query']});
    (res.result || []).forEach(function (u) {
      store.setProperty('OFFSET', String(u.update_id + 1));
      try {
        if (u.callback_query && String(u.callback_query.message.chat.id) === chatId_()) {
          onButton_(u.callback_query);
        } else if (u.message && String(u.message.chat.id) === chatId_() && u.message.text) {
          onText_(u.message);
        }
      } catch (err) {
        say_('Something went wrong: ' + esc_(String(err)));
      }
    });
  } finally {
    lock.releaseLock();
  }
}

// ---------- buttons ----------

function onButton_(cq) {
  var parts = String(cq.data || '').split('|');
  var action = parts[0], id = parts[1];
  var item = find_('ID', id);
  telegram_('answerCallbackQuery', {callback_query_id: cq.id});
  if (!item) { say_('I could not find that draft in the Outreach tab.'); return; }
  var msgId = cq.message.message_id;

  if (action === 'sk') {
    update_(item, {'Status': 'Skipped', 'Updated': today_()});
    removeButtons_(msgId);
    say_('Skipped ' + esc_(item.Person || item.Company) + '. Nothing was sent.');
    return;
  }

  if (action === 'ed') {
    update_(item, {'Status': 'Changes requested', 'Updated': today_()});
    PropertiesService.getScriptProperties().setProperty('PENDING_ID', item.ID);
    telegram_('sendMessage', {
      chat_id: chatId_(), parse_mode: 'HTML',
      text: 'What should I change for <b>' + esc_(item.Person || item.Company) + '</b>?\n' +
            'For example: "shorter", "mention Halodoc", "less formal".\n' +
            'Or send the exact text: start with <code>note:</code> (LinkedIn) or <code>email:</code>.',
      reply_markup: {force_reply: true, input_field_placeholder: 'What to change...'}
    });
    return;
  }

  if (item.Status === 'Replaced') {
    removeButtons_(msgId);
    say_('This draft was replaced by a newer one for ' + esc_(item.Person || item.Company) + '. Use the newer message.');
    return;
  }

  if (action === 'ok') {
    if (item.Status === 'Email sent' || item.Status === 'Approved - send on LinkedIn' || item.Status === 'Sent on LinkedIn') {
      say_('Already approved earlier: ' + esc_(item.Person || item.Company) + '.');
      return;
    }
    removeButtons_(msgId);
    var done = [];
    if (item.Email) {
      MailApp.sendEmail(item.Email, item['Email subject'], item['Email body']);
      done.push('Email sent to ' + esc_(item.Email) + ' ✅');
    }
    var status = item.Email ? 'Email sent' : 'Approved - send on LinkedIn';
    update_(item, {'Status': status, 'Updated': today_(), 'Sent': item.Email ? today_() : ''});
    var lines = done.concat([
      '<b>LinkedIn for ' + esc_(item.Person || item.Company) + '</b>',
      '1. Open: <a href="' + esc_(item.LinkedIn) + '">' + (String(item.LinkedIn).indexOf('/in/') > -1 ? 'their profile' : 'LinkedIn search') + '</a>',
      '2. Tap <b>Connect</b> → <b>Add a note</b> → paste this (tap it to copy):',
      '<code>' + esc_(item['LinkedIn note']) + '</code>',
      '3. After they accept, send this message:',
      '<code>' + esc_(item['Follow-up message']) + '</code>',
      'Then set Status to "Sent on LinkedIn" in the Outreach tab.'
    ]);
    say_(lines.join('\n'));
  }
}

// ---------- your replies (feedback) ----------

function onText_(msg) {
  var text = String(msg.text).trim();
  if (text.charAt(0) === '/') return;
  var store = PropertiesService.getScriptProperties();
  var item = null;
  if (msg.reply_to_message) item = find_('Telegram message', String(msg.reply_to_message.message_id));
  if (!item && store.getProperty('PENDING_ID')) item = find_('ID', store.getProperty('PENDING_ID'));
  if (!item) { say_('Tap ✏️ Change under a draft first, then send what to change.'); return; }

  var drafts = {
    linkedin_note: item['LinkedIn note'], email_subject: item['Email subject'],
    email_body: item['Email body'], follow_up: item['Follow-up message']
  };
  var lower = text.toLowerCase();
  if (lower.indexOf('note:') === 0) {
    drafts.linkedin_note = text.slice(5).trim();
  } else if (lower.indexOf('email:') === 0) {
    drafts.email_body = text.slice(6).trim();
  } else {
    say_('Rewriting for ' + esc_(item.Person || item.Company) + '...');
    var rewritten = gemini_(rewritePrompt_(drafts, text, item));
    if (!rewritten) { say_('Gemini could not rewrite it just now. Try again in a minute, or send the exact text with note: / email:'); return; }
    ['linkedin_note', 'email_subject', 'email_body', 'follow_up'].forEach(function (k) {
      if (rewritten[k]) drafts[k] = String(rewritten[k]);
    });
  }
  drafts.linkedin_note = fitNote_(drafts.linkedin_note);
  var version = Number(item.Version || 1) + 1;
  var feedback = (item['My feedback'] ? item['My feedback'] + '\n' : '') + 'v' + version + ': ' + text;
  update_(item, {
    'LinkedIn note': drafts.linkedin_note, 'Email subject': drafts.email_subject,
    'Email body': drafts.email_body, 'Follow-up message': drafts.follow_up,
    'Version': String(version), 'My feedback': feedback, 'Status': 'Awaiting approval', 'Updated': today_()
  });
  store.deleteProperty('PENDING_ID');
  item = find_('ID', item.ID);
  var sent = sendDraft_(item);
  update_(item, {'Telegram message': String(sent)});
}

// ---------- drafts ----------

function sendDraft_(item) {
  var lines = [
    '<b>' + esc_(item.Company) + ' · ' + esc_(item['Job title']) + '</b>',
    'To: <b>' + esc_(item.Person || 'No one found yet') + '</b>' +
      (item['Person title'] ? ' - ' + esc_(item['Person title']) : '') + ' (' + esc_(item.Role) + ')'
  ];
  if (item.LinkedIn) lines.push('<a href="' + esc_(item.LinkedIn) + '">LinkedIn</a>');
  if (item.Email) lines.push('Email: ' + esc_(item.Email));
  lines.push('\n<b>LinkedIn note</b> (' + String(item['LinkedIn note']).length + '/300):\n<code>' + esc_(item['LinkedIn note']) + '</code>');
  if (item.Email) lines.push('\n<b>Email</b> - ' + esc_(item['Email subject']) + '\n' + esc_(item['Email body']));
  lines.push('\nVersion ' + item.Version + '. Tap ✏️ Change and reply with what to change.');
  var res = telegram_('sendMessage', {
    chat_id: chatId_(), parse_mode: 'HTML', disable_web_page_preview: true,
    text: lines.join('\n').slice(0, 3900),
    reply_markup: {inline_keyboard: [[
      {text: '✅ Approve', callback_data: 'ok|' + item.ID},
      {text: '✏️ Change', callback_data: 'ed|' + item.ID},
      {text: '❌ Skip', callback_data: 'sk|' + item.ID}
    ]]}
  });
  return res.result ? res.result.message_id : '';
}

function fitNote_(note) {
  note = String(note || '').trim();
  if (note.length <= 300) return note;
  var cut = note.slice(0, 295);
  var i = cut.lastIndexOf('. ');
  return ((i > 100 ? cut.slice(0, i + 1) : cut) + ' - Anuptha').slice(0, 300);
}

function rewritePrompt_(current, feedback, item) {
  return 'Rewrite Anuptha\'s outreach drafts based on her feedback. Use ONLY facts from her profile; never invent.\n' +
    'Keep the LinkedIn note at most 280 characters. Keep what she did not ask to change.\n\n' +
    'HER PROFILE:\n' + PROFILE + '\n\n' +
    'JOB: ' + item['Job title'] + ' at ' + item.Company + '. PERSON: ' + (item.Person || 'unknown') +
    ' (' + item.Role + ', ' + (item['Person title'] || '') + ').\n\n' +
    'CURRENT DRAFTS (JSON): ' + JSON.stringify(current) + '\n\n' +
    'HER FEEDBACK: ' + feedback + '\n\n' +
    'Return JSON with the same keys: "linkedin_note", "email_subject", "email_body", "follow_up".';
}

// ---------- Gemini ----------

function gemini_(prompt) {
  var key = props_().GEMINI_API_KEY;
  var model = pickModel_(key);
  var res = UrlFetchApp.fetch('https://generativelanguage.googleapis.com/v1beta/' + model + ':generateContent?key=' + key, {
    method: 'post', contentType: 'application/json', muteHttpExceptions: true,
    payload: JSON.stringify({contents: [{parts: [{text: prompt}]}],
      generationConfig: {temperature: 0.6, responseMimeType: 'application/json'}})
  });
  if (res.getResponseCode() !== 200) return null;
  try {
    var body = JSON.parse(res.getContentText());
    return JSON.parse(body.candidates[0].content.parts[0].text);
  } catch (e) {
    return null;
  }
}

function pickModel_(key) {
  var store = PropertiesService.getScriptProperties();
  var cached = store.getProperty('GEMINI_MODEL');
  if (cached) return cached;
  var res = UrlFetchApp.fetch('https://generativelanguage.googleapis.com/v1beta/models?pageSize=200&key=' + key, {muteHttpExceptions: true});
  var models = (JSON.parse(res.getContentText()).models || []).filter(function (m) {
    var n = m.name;
    return n.indexOf('gemini') > -1 && (m.supportedGenerationMethods || []).indexOf('generateContent') > -1 &&
      !/image|tts|audio|live|embedding|vision|preview|exp|thinking/.test(n);
  }).map(function (m) { return m.name; });
  if (!models.length) throw new Error('No Gemini model available for this key.');
  models.sort(function (a, b) { return score_(b) - score_(a); });
  store.setProperty('GEMINI_MODEL', models[0]);
  return models[0];
}

function score_(name) {
  var v = Number((name.match(/(\d+(?:\.\d+)?)/) || [0, 0])[1]);
  var flash = name.indexOf('flash') > -1, lite = name.indexOf('lite') > -1;
  return (flash && !lite ? 1000 : flash ? 500 : 0) + v;
}

// ---------- sheet helpers ----------

function sheet_() {
  var sh = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(TAB);
  if (!sh) throw new Error('No "' + TAB + '" tab yet. It appears after Agent 2 prepares the first drafts.');
  return sh;
}

function find_(column, value) {
  if (!value) return null;
  var sh = sheet_();
  var data = sh.getDataRange().getValues();
  var head = data[0], col = head.indexOf(column);
  for (var r = data.length - 1; r >= 1; r--) {
    if (String(data[r][col]) === String(value)) {
      var item = {_row: r + 1};
      head.forEach(function (h, i) { item[h] = data[r][i]; });
      return item;
    }
  }
  return null;
}

function update_(item, changes) {
  var sh = sheet_();
  var head = sh.getRange(1, 1, 1, sh.getLastColumn()).getValues()[0];
  Object.keys(changes).forEach(function (k) {
    var c = head.indexOf(k);
    if (c > -1) sh.getRange(item._row, c + 1).setValue(changes[k]);
  });
}

// ---------- Telegram helpers ----------

function props_() {
  return PropertiesService.getScriptProperties().getProperties();
}

function chatId_() {
  return String(props_().TELEGRAM_CHAT_ID || '').replace(/[^0-9-]/g, '');
}

function telegram_(method, payload) {
  var token = String(props_().TELEGRAM_BOT_TOKEN || '');
  var m = token.match(/(\d{6,}:[A-Za-z0-9_-]{20,})/);
  if (m) token = m[1];
  var res = UrlFetchApp.fetch('https://api.telegram.org/bot' + token + '/' + method, {
    method: 'post', contentType: 'application/json', muteHttpExceptions: true, payload: JSON.stringify(payload)
  });
  return JSON.parse(res.getContentText() || '{}');
}

function say_(html) {
  telegram_('sendMessage', {chat_id: chatId_(), parse_mode: 'HTML', disable_web_page_preview: true, text: html});
}

function removeButtons_(messageId) {
  telegram_('editMessageReplyMarkup', {chat_id: chatId_(), message_id: messageId, reply_markup: {inline_keyboard: []}});
}

function esc_(s) {
  return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function today_() {
  return Utilities.formatDate(new Date(), 'Asia/Kolkata', 'yyyy-MM-dd');
}
