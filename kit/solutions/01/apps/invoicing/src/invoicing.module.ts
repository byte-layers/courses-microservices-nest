import { Module } from '@nestjs/common';
import { InvoicingController } from './invoicing.controller.js';
import { InvoicingService } from './invoicing.service.js';

@Module({
  imports: [],
  controllers: [InvoicingController],
  providers: [InvoicingService],
})
export class InvoicingModule {}
