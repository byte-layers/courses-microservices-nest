import { Injectable, type OnApplicationShutdown } from '@nestjs/common';
import { type ClientProxy, ClientProxyFactory, RpcException, Transport } from '@nestjs/microservices';
import { resolve } from '@hopla/registry';

// Trouve pricing dans Consul à chaque appel, et garde un client TCP par exemplaire.
@Injectable()
export class PricingClient implements OnApplicationShutdown {
  private readonly clients = new Map<string, ClientProxy>();
  private next = 0;

  async pick(): Promise<ClientProxy> {
    const instances = await resolve('pricing');
    if (instances.length === 0) {
      throw new RpcException({ status: 503, message: "Consul ne connaît aucun exemplaire de pricing en bonne santé" });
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
