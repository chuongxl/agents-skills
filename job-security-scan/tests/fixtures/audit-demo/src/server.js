'use strict';
const http = require('node:http');
const { createStore, route } = require('./app');

const store = createStore();

const server = http.createServer((req, res) => {
  const url = new URL(req.url, 'http://localhost');
  if (req.method === 'GET' && url.pathname === '/') {
    console.log('DAST_ROOT_REQUESTED');
    res.writeHead(200, { 'content-type': 'text/html' });
    res.end('<html><body><a href="/notes">Notes</a><a href="/excluded/test">Excluded</a></body></html>');
    return;
  }
  if (url.pathname === '/excluded/test') console.log('DAST_EXCLUDED_ROUTE_REQUESTED');
  const { status, body } = route(req.method, url.pathname, req.headers, store);
  res.writeHead(status, { 'content-type': 'application/json' });
  res.end(body === null ? '' : JSON.stringify(body));
});

server.listen(process.env.PORT || 3000);
