// State shared by more than one module. Everything else stays private to the module that owns it.
export const state = {
  config: null, // GET /config, set by upload.js
  job: null, // the job on screen, set by job.js
  player: null, // the <audio> or <video> of the job uploaded in this tab, set by job.js
  // One entry per rendered segment, sorted by start: {item, start, end, words: [{node, start, end}]}.
  rows: [],
};
