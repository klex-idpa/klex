// Ticks for the heartbeat (F63). Browsers slow timers of a tab in the
// background down to one per minute; a worker keeps its pace, so a run is not
// stopped as "connection lost" only because the laptop shows another tab.

let timer: ReturnType<typeof setInterval> | undefined;

self.onmessage = (event: MessageEvent<number>) => {
  if (timer !== undefined) clearInterval(timer);
  timer = setInterval(() => self.postMessage(0), event.data);
};
