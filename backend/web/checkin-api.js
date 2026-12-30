// For Member C. Talks to the server, so the page only has to show things.
//
//   let view = await checkin.start();
//   view = await checkin.reply("Okay, 9.");
//
// Every call returns the server's latest view. See docs/part-c-guide.md.
// If the AI or the connection fails, the call throws and nothing is lost: offer Retry or Skip.
const checkin = {
  view: null,

  // To remember a patient between check-ins, open the page with their number, such as
  // ?patient=1042, or let them type it in the chat. Use made-up patients only.
  patient: new URLSearchParams(location.search).get('patient'),

  start() { return this.send('/api/start', this.patient ? { patient: this.patient } : {}); },
  reply(text) { return this.turn({ action: 'reply', text }); },       // anything the patient types
  skip() { return this.turn({ action: 'skip' }); },                   // the Skip button
  confirm() { return this.turn({ action: 'confirm' }); },             // the Confirm button on the summary
  edit(field) { return this.turn({ action: 'edit', field }); },       // Edit beside "pain": the chat asks it again

  turn(action) {
    const { session_id, revision } = this.view;
    return this.send('/api/turn', { session_id, revision, ...action });
  },

  async send(address, body) {
    const response = await fetch(address, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    });
    // 409 means an old or repeated click. The server sends its latest view, so just show that.
    if (!response.ok && response.status !== 409) throw new Error(`Server said ${response.status}`);
    this.view = await response.json();
    return this.view;
  },
};
