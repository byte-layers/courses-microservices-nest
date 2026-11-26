import { setTimeout as sleep } from 'node:timers/promises';
import { Injectable, Logger } from '@nestjs/common';

@Injectable()
export class InvoicingService {
  private readonly logger = new Logger('invoicing');

  async generate(rideId: string, priceCents: number, redelivered: boolean): Promise<void> {
    this.logger.log(`facture de la course ${rideId} : début${redelivered ? ' (message redistribué)' : ''}`);
    await sleep(2000); // la génération du PDF prend du temps
    this.logger.log(`facture de la course ${rideId} : prête, ${priceCents / 100} €`);
  }
}
