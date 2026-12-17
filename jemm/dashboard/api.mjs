/** The live API acknowledges commands; it does not currently expose TV state. */
export class CommandError extends Error {
  constructor(message, outcome = 'unknown') { super(message); this.outcome = outcome; }
}

export class CommandClient {
  constructor({fetcher = globalThis.fetch.bind(globalThis), timeout = 12000} = {}) {
    this.fetcher = fetcher;
    this.timeout = timeout;
    this.pending = false;
  }
  async send(text) {
    text = text.trim();
    if (!text || text.length > 1000) throw new CommandError('Enter a command of 1–1000 characters.', 'invalid');
    if (this.pending) throw new CommandError('A command is already being sent. Please wait.', 'busy');
    this.pending = true;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), this.timeout);
    try {
      const response = await this.fetcher('/command', {
        method: 'POST', headers: {'Content-Type': 'application/json', 'ngrok-skip-browser-warning': 'true'},
        body: JSON.stringify({text}), signal: controller.signal, redirect: 'error', cache: 'no-store'
      });
      if (!response.ok) throw new CommandError(`Service returned HTTP ${response.status}. Check Jemm before sending again.`);
      const body = await response.text();
      if (body.length > 65536) throw new CommandError('The service returned an unexpectedly large reply. Check Jemm before retrying.');
      let data;
      try { data = JSON.parse(body); } catch { throw new CommandError('The service did not return a readable command reply. Check Jemm before retrying.'); }
      if (!data || typeof data !== 'object' || Array.isArray(data)) throw new CommandError('The service returned an unexpected reply. Check Jemm before retrying.');
      const status = typeof data.status === 'string' ? data.status.toLowerCase() : '';
      if (['failed','error','unavailable','unconfirmed','partial','interrupted'].includes(status)) {
        return {outcome: 'failed', label: 'Not confirmed', message: 'Jemm reported a problem. Check the result before sending again.', data};
      }
      if (data.source === 'simulated') return {outcome: 'simulated', label: 'Simulation', message: 'This result describes a simulated device, not a physical action.', data};
      if (status === 'ok' || status === 'accepted') return {outcome: 'accepted', label: 'Accepted', message: 'The service received your request. Device activity has not been verified.', data};
      if (status === 'completed') return {outcome: 'reported', label: 'Server reported', message: 'The server reported completion. This dashboard has no independent device readback.', data};
      return {outcome: 'unknown', label: 'Reply received', message: 'A reply arrived, but it did not confirm the result. Check Jemm before retrying.', data};
    } catch (error) {
      if (error instanceof CommandError) throw error;
      if (controller.signal.aborted) throw new CommandError('The request timed out. Jemm may have received it; check before sending again.');
      throw new CommandError('Connection interrupted. Jemm may have received the request; check before sending again.');
    } finally {
      clearTimeout(timer);
      this.pending = false;
    }
  }
}
