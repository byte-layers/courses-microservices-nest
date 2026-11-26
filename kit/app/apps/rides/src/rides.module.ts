import { Module } from '@nestjs/common';
import { ClientsModule, Transport } from '@nestjs/microservices';
import { PORTS } from '@hopla/contracts';
import { PRICING_CLIENT } from './pricing-client.js';
import { RidesController } from './rides.controller.js';
import { RidesService } from './rides.service.js';

@Module({
  imports: [
    // TODO (étape 0) : enregistrer un client TCP vers pricing, injectable sous le nom PRICING_CLIENT.
    //  - ClientsModule.register([{ name, transport, options: { host, port } }]) ;
    //  - host : process.env.PRICING_HOST, ou '127.0.0.1' par défaut ;
    //  - port : process.env.PRICING_PORT, ou PORTS.pricing par défaut.
  ],
  controllers: [RidesController],
  providers: [RidesService],
})
export class RidesModule {}
