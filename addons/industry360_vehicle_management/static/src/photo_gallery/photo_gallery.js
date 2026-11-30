import { Component, onWillStart, onWillUpdateProps, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { FileModel } from "@web/core/file_viewer/file_model";
import { useFileViewer } from "@web/core/file_viewer/file_viewer_hook";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

const PHOTO = "industry360.vehicle.photo";
const PHOTO_FIELDS = ["name", "photo_type_id", "is_main", "sequence", "note", "write_date", "create_uid", "protected"];

/** A vehicle photo shown in Odoo's own full-screen file viewer (zoom, previous/next). */
class VehiclePhotoFile extends FileModel {
    get urlRoute() {
        return `/web/image/${PHOTO}/${this.id}/image_1920`;
    }
    get urlQueryParams() {
        return this.checksum ? { unique: this.checksum } : {};
    }
}

function m2oId(value) {
    if (!value) {
        return false;
    }
    return Array.isArray(value) ? value[0] : value.id;
}

function readAsBase64(file) {
    return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result).split(",")[1]);
        reader.onerror = reject;
        reader.readAsDataURL(file);
    });
}

export class VehiclePhotoGallery extends Component {
    static template = "industry360_vehicle_management.VehiclePhotoGallery";
    static props = { ...standardFieldProps, mode: { type: String, optional: true } };
    static defaultProps = { mode: "full" };

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.fileViewer = useFileViewer();
        this.state = useState({
            photos: [],
            specPhotos: [],
            types: [],
            typeId: false,
            uploading: false,
            dragId: false,
        });
        this.loadedKey = null;
        onWillStart(() => this.load(this.props));
        onWillUpdateProps((nextProps) => {
            if (this.keyOf(nextProps) !== this.loadedKey) {
                return this.load(nextProps);
            }
        });
    }

    keyOf(props) {
        const record = props.record;
        return `${record.resModel}:${record.resId}:${m2oId(record.data.product_id)}`;
    }

    get isLot() {
        return this.props.record.resModel === "stock.lot";
    }

    get targetField() {
        return this.isLot ? "lot_id" : "product_id";
    }

    get resId() {
        return this.props.record.resId;
    }

    async load(props) {
        this.loadedKey = this.keyOf(props);
        const record = props.record;
        if (!this.state.types.length) {
            this.state.types = await this.orm.searchRead(
                "industry360.vehicle.photo.type", [], ["name", "protected"], { order: "sequence, id" }
            );
            this.state.typeId = this.state.types.length ? this.state.types[0].id : false;
        }
        if (!record.resId) {
            this.state.photos = [];
            this.state.specPhotos = [];
            return;
        }
        const field = record.resModel === "stock.lot" ? "lot_id" : "product_id";
        this.state.photos = await this.orm.searchRead(PHOTO, [[field, "=", record.resId]], PHOTO_FIELDS, {
            order: "sequence, id",
        });
        const productId = record.resModel === "stock.lot" ? m2oId(record.data.product_id) : false;
        this.state.specPhotos = productId
            ? await this.orm.searchRead(PHOTO, [["product_id", "=", productId]], PHOTO_FIELDS, {
                  order: "sequence, id",
              })
            : [];
    }

    async refresh() {
        await this.load(this.props);
        const record = this.props.record;
        if (record.resId && !record.dirty) {
            await record.load();
        }
    }

    thumbUrl(photo, size = "image_256") {
        return `/web/image/${PHOTO}/${photo.id}/${size}?unique=${encodeURIComponent(photo.write_date || "")}`;
    }

    get groups() {
        const groups = [];
        for (const type of this.state.types) {
            const photos = this.state.photos.filter((p) => m2oId(p.photo_type_id) === type.id);
            if (photos.length) {
                groups.push({ type, photos });
            }
        }
        return groups;
    }

    get allPhotos() {
        return [...this.state.photos, ...this.state.specPhotos];
    }

    toFile(photo) {
        return Object.assign(new VehiclePhotoFile(), {
            id: photo.id,
            name: photo.name || _t("Photo %s", photo.id),
            mimetype: "image/jpeg",
            checksum: photo.write_date,
        });
    }

    openViewer(photo) {
        const list = this.state.photos.some((p) => p.id === photo.id) ? this.state.photos : this.state.specPhotos;
        const files = list.map((p) => this.toFile(p));
        const file = files.find((f) => f.id === photo.id);
        this.fileViewer.open(file, files);
    }

    openStripViewer(photo) {
        const files = this.allPhotos.map((p) => this.toFile(p));
        this.fileViewer.open(files.find((f) => f.id === photo.id), files);
    }

    onTypeChange(ev) {
        this.state.typeId = parseInt(ev.target.value);
    }

    async onFilesSelected(ev) {
        const files = [...ev.target.files];
        ev.target.value = "";
        if (!files.length || !this.resId) {
            return;
        }
        this.state.uploading = true;
        try {
            const values = [];
            for (const file of files) {
                values.push({
                    [this.targetField]: this.resId,
                    photo_type_id: this.state.typeId,
                    image_1920: await readAsBase64(file),
                    name: file.name,
                });
            }
            await this.orm.create(PHOTO, values);
            this.notification.add(_t("%s photo(s) added.", values.length), { type: "success" });
        } finally {
            this.state.uploading = false;
        }
        await this.refresh();
    }

    async setMain(photo) {
        await this.orm.call(PHOTO, "action_set_main", [[photo.id]]);
        await this.refresh();
    }

    deletePhoto(photo) {
        this.dialog.add(ConfirmationDialog, {
            body: _t("Delete this photo?"),
            confirmLabel: _t("Delete"),
            confirm: async () => {
                await this.orm.unlink(PHOTO, [photo.id]);
                await this.refresh();
            },
            cancel: () => {},
        });
    }

    onDragStart(photo) {
        this.state.dragId = photo.id;
    }

    async onDrop(target) {
        const dragId = this.state.dragId;
        this.state.dragId = false;
        if (!dragId || dragId === target.id) {
            return;
        }
        const ids = this.state.photos.map((p) => p.id).filter((id) => id !== dragId);
        ids.splice(ids.indexOf(target.id), 0, dragId);
        await this.orm.call(PHOTO, "action_resequence", [ids]);
        await this.refresh();
    }
}

export const vehiclePhotoGallery = {
    component: VehiclePhotoGallery,
    displayName: _t("Vehicle Photos"),
    supportedTypes: ["one2many", "integer"],
    relatedFields: [{ name: "display_name", type: "char" }],
    isEmpty: () => false,
    extractProps: ({ options }) => ({ mode: options.mode || "full" }),
};

registry.category("fields").add("i360_vehicle_photos", vehiclePhotoGallery);
