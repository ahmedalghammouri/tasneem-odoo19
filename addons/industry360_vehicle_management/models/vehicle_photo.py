from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from odoo.addons.industry360_automotive.models.stock_lot import MANAGER_GROUP


class VehiclePhotoType(models.Model):
    _name = 'industry360.vehicle.photo.type'
    _description = 'Vehicle Photo Type'
    _order = 'sequence, id'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    protected = fields.Boolean(
        string='Manager-only Deletion',
        help='Photos of this type are evidence (for example damage on receipt or handover): '
             'only a Vehicle Manager can delete them.')


class VehiclePhoto(models.Model):
    """A photo of one vehicle (VIN) or of a specification (product variant).

    image.mixin keeps the original at most 1920 px and derives 1024/512/256/128 px
    versions, so storage stays small and lists load thumbnails only.
    """
    _name = 'industry360.vehicle.photo'
    _description = 'Vehicle Photo'
    _inherit = ['image.mixin']
    _order = 'sequence, id'

    name = fields.Char(string='Description')
    lot_id = fields.Many2one('stock.lot', string='Vehicle (VIN)', ondelete='cascade', index='btree_not_null')
    product_id = fields.Many2one('product.product', string='Specification', ondelete='cascade',
                                 index='btree_not_null')
    photo_type_id = fields.Many2one(
        'industry360.vehicle.photo.type', string='Photo Type', required=True, ondelete='restrict',
        default=lambda self: self.env.ref('industry360_vehicle_management.photo_type_other',
                                          raise_if_not_found=False))
    protected = fields.Boolean(related='photo_type_id.protected')
    sequence = fields.Integer(default=10)
    is_main = fields.Boolean(string='Main Photo', copy=False)
    note = fields.Text()
    user_id = fields.Many2one('res.users', string='Uploaded by', related='create_uid')
    upload_date = fields.Datetime(string='Uploaded on', related='create_date')
    company_id = fields.Many2one('res.company', string='Company', index=True,
                                 default=lambda self: self.env.company)

    _one_target = models.Constraint(
        'CHECK((lot_id IS NULL) <> (product_id IS NULL))',
        'A photo belongs either to a vehicle (VIN) or to a specification, not both.',
    )
    _one_main_per_vehicle = models.UniqueIndex(
        '(lot_id) WHERE is_main AND lot_id IS NOT NULL',
        'A vehicle has only one main photo.',
    )
    _one_main_per_spec = models.UniqueIndex(
        '(product_id) WHERE is_main AND product_id IS NOT NULL',
        'A specification has only one main photo.',
    )

    def _i360_siblings(self):
        self.ensure_one()
        domain = [('lot_id', '=', self.lot_id.id)] if self.lot_id else [('product_id', '=', self.product_id.id)]
        return self.sudo().search(domain + [('id', '!=', self.id)])

    @api.model_create_multi
    def create(self, vals_list):
        Lot = self.env['stock.lot']
        for vals in vals_list:
            if vals.get('lot_id') and not vals.get('company_id'):
                lot = Lot.browse(vals['lot_id'])
                company = lot.sudo().i360_vm_company_id
                if company:  # the record rule then refuses a branch the user does not work in
                    vals['company_id'] = company.id
            if vals.get('product_id') and 'company_id' not in vals:
                vals['company_id'] = False  # specification photos are shared by all branches
            wants_main = vals.pop('is_main', False)
            vals['is_main'] = False
            vals['_i360_wants_main'] = wants_main
        wants = [vals.pop('_i360_wants_main') for vals in vals_list]
        photos = super().create(vals_list)
        for photo, wants_main in zip(photos, wants):
            if wants_main or not photo._i360_siblings().filtered('is_main'):
                photo._i360_make_main()
        return photos

    def write(self, vals):
        if vals.get('is_main'):
            vals = dict(vals)
            vals.pop('is_main')
            res = super().write(vals) if vals else True
            for photo in self:
                photo._i360_make_main()
            return res
        return super().write(vals)

    def _i360_make_main(self):
        self.ensure_one()
        self._i360_siblings().filtered('is_main').sudo().write({'is_main': False})
        super(VehiclePhoto, self.sudo()).write({'is_main': True})

    def action_set_main(self):
        for photo in self:
            photo.check_access('write')
            photo._i360_make_main()
        return True

    @api.model
    def action_resequence(self, photo_ids):
        """Gallery drag and drop: ``photo_ids`` in their new order."""
        photos = self.browse(photo_ids).exists()
        photos.check_access('write')
        for sequence, photo in enumerate(photos, start=1):
            if photo.sequence != sequence:
                photo.sequence = sequence
        return True

    def _i360_check_unlink(self):
        if self.env.su or self.env.user.has_group(MANAGER_GROUP):
            return
        for photo in self:
            if photo.product_id:
                raise AccessError(_('Only a Vehicle Manager can delete specification photos.'))
            if photo.photo_type_id.protected:
                raise AccessError(_(
                    'Only a Vehicle Manager can delete "%s" photos: they are evidence.', photo.photo_type_id.name))
            if photo.create_uid != self.env.user:
                raise AccessError(_('You can only delete photos you uploaded yourself.'))
            if photo.lot_id.commercial_state == 'delivered':
                raise UserError(_('Photos of a delivered vehicle cannot be deleted.'))

    def unlink(self):
        self._i360_check_unlink()
        mains = self.filtered('is_main')
        targets = [(p.lot_id, p.product_id) for p in mains]
        res = super().unlink()
        for lot, product in targets:
            domain = [('lot_id', '=', lot.id)] if lot else [('product_id', '=', product.id)]
            successor = self.sudo().search(domain, order='sequence, id', limit=1)
            if successor:
                successor._i360_make_main()
        return res
