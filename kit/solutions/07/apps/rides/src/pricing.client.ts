import { Injectable, type OnApplicationShutdown } from '@nestjs/common';
import { type ClientProxy, ClientProxyFactory, RpcException, Transport } from '@nestjs/microservices';
import { PORTS } from '@hopla/contracts';
import { type Instance, resolve } from '@hopla/registry';

// L'adresse de pricing quand on n'utilise pas Consul.
const FIXED: Instance = {
  host: process.env.PRICING_HOST ?? '127.0.0.1',
  port: Number(process.env.PRICING_PORT ?? PORTS.pricing),
};

// Cherche un exemplaire de pricing à chaque appel, et garde un client TCP par exemplaire.
@Injectable()
export class PricingClient implements OnApplicationShutdown {
  private readonly clients = new Map<string, ClientProxy>();
  private next = 0;

  async pick(): Promise<ClientProxy> {
    const instances = await resolve('pricing', FIXED);
    if (instances.length === 0) {
      throw new RpcException({ status: 503, message: 'Consul ne connaît aucun exemplaire de pricing en bonne santé' });
    }
    const { host, port } = instances[this.next++ % instances.length];
    const key = `${host}:${port}`;
    let client = this.clients.get(key);
    if (!client) {
      client = ClientProxyFactory.create({ transport: Transport.TCP, options: { host, port } });
      this.clients.set(key, client);
    }
    return client;
  }

  async onApplicationShutdown() {
    await Promise.all([...this.clients.values()].map((c) => c.close()));
  }
}
