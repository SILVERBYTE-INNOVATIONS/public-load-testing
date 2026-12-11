import http from 'k6/http';
import { check } from 'k6';

export const options = {
  stages: [
    { duration: '30s', target: 10 },
    { duration: '2m', target: 100 },
    { duration: '2m', target: 300 },
    { duration: '1m', target: 500 },
    { duration: '30s', target: 0 },
  ],
  thresholds: {
    // Graceful degradation: no long hangs, some "busy" 503s are acceptable
    http_req_duration: ['p(95)<5000'],  // 5s, not 60s
    http_req_failed: ['rate<0.15'],     // up to 15% 503s OK under dependency failure
  },
};

const QUERIES = ['speaker', 'pro', 'wireless', 'monitor', 'eco', 'hub'];

export default function () {
  const q = QUERIES[Math.floor(Math.random() * QUERIES.length)];
  const res = http.get(`http://localhost:8000/products?q=${q}&limit=20`);
  check(res, {
    'status is 200 or 503': (r) => r.status === 200 || r.status === 503,
  });
}