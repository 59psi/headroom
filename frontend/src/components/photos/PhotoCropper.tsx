import { Icon } from '../ui/Icon';
import { useCallback, useState } from 'react';
import Cropper, { type Area } from 'react-easy-crop';
import { Modal } from '../common/Modal';
import { ErrorNote } from '../common/ErrorNote';

interface Props {
  imageUrl: string;
  filename: string;
  onCancel: () => void;
  /** Skip cropping and keep the file exactly as picked. */
  onUseOriginal: () => void;
  onCropped: (file: File) => void;
}

/**
 * Crop the source image client-side via canvas, then return a JPEG blob.
 * Free aspect ratio + 90° rotation. Skips filter / exposure adjustments —
 * those belong in a dedicated photo app, not here.
 */
async function getCroppedJpeg(
  imageSrc: string,
  area: Area,
  rotation: number,
  filename: string,
): Promise<File> {
  const img = await loadImage(imageSrc);
  const canvas = document.createElement('canvas');
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('canvas 2d context unavailable');

  // Compute rotated bounding box and draw the rotated image onto a workspace
  const rad = (rotation * Math.PI) / 180;
  const sin = Math.abs(Math.sin(rad));
  const cos = Math.abs(Math.cos(rad));
  const rotatedW = Math.floor(img.width * cos + img.height * sin);
  const rotatedH = Math.floor(img.width * sin + img.height * cos);

  const work = document.createElement('canvas');
  work.width = rotatedW;
  work.height = rotatedH;
  const wctx = work.getContext('2d')!;
  wctx.translate(rotatedW / 2, rotatedH / 2);
  wctx.rotate(rad);
  wctx.drawImage(img, -img.width / 2, -img.height / 2);

  // Crop the workspace down to the requested area
  canvas.width = Math.floor(area.width);
  canvas.height = Math.floor(area.height);
  ctx.drawImage(
    work,
    Math.floor(area.x), Math.floor(area.y),
    Math.floor(area.width), Math.floor(area.height),
    0, 0,
    Math.floor(area.width), Math.floor(area.height),
  );

  const blob: Blob = await new Promise((resolve, reject) => {
    canvas.toBlob(b => {
      if (b) resolve(b);
      else reject(new Error('canvas.toBlob failed'));
    }, 'image/jpeg', 0.92);
  });

  return new File([blob], croppedFileName(filename), { type: 'image/jpeg' });
}

/**
 * The name a crop is uploaded under: always `.jpg`, because it IS a JPEG now
 * whatever was picked — a `photo.heic` crop still named `.heic` would send the
 * server's pipeline down the HEIC path for JPEG bytes.
 */
export function croppedFileName(filename: string): string {
  const base = filename.replace(/\.[^/.]+$/, '') || 'photo';
  return `${base}.jpg`;
}

function loadImage(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = (e) => reject(e);
    img.src = src;
  });
}

export function PhotoCropper({ imageUrl, filename, onCancel, onUseOriginal, onCropped }: Props) {
  const [crop, setCrop] = useState({ x: 0, y: 0 });
  const [zoom, setZoom] = useState(1);
  const [rotation, setRotation] = useState(0);
  const [croppedArea, setCroppedArea] = useState<Area | null>(null);
  const [working, setWorking] = useState(false);
  const [cropError, setCropError] = useState<unknown>(null);

  const onCropComplete = useCallback((_pct: Area, pixels: Area) => {
    setCroppedArea(pixels);
  }, []);

  async function applyCrop() {
    if (!croppedArea) return;
    setWorking(true);
    setCropError(null);
    try {
      const file = await getCroppedJpeg(imageUrl, croppedArea, rotation, filename);
      onCropped(file);
    } catch (err) {
      // `try/finally` alone left this an unhandled rejection: the modal
      // stayed open with the button re-enabled and no word about why.
      setCropError(err);
    } finally {
      setWorking(false);
    }
  }

  return (
    <Modal title="Crop photo" onClose={onCancel} maxWidth={600} bodyClassName="hr-cropper-body"
      footer={(
        <>
          {/* Three distinct intents, three buttons. "Use Original" used to be
              wired to Cancel, so dismissing the cropper — including a stray
              tap on the backdrop — uploaded the photo anyway. On the hat page
              that replaced the picture and re-ran the whole pipeline. */}
          <button type="button" className="btn btn-outline-secondary hr-modal-foot-start" onClick={onCancel}>Cancel</button>
          <button type="button" className="btn btn-outline-secondary" onClick={onUseOriginal}>
            Use original
          </button>
          <button
            type="button"
            className="btn btn-primary"
            onClick={applyCrop}
            disabled={!croppedArea || working}
          >
            {working ? 'Cropping…' : 'Use crop'}
          </button>
          <ErrorNote
            of={{ isError: cropError != null, error: cropError }}
            what="Could not crop"
            className="w-100 mt-2"
          />
        </>
      )}
    >

      <div className="hr-cropper-stage">
        <Cropper
          image={imageUrl}
          crop={crop}
          zoom={zoom}
          rotation={rotation}
          aspect={undefined /* free aspect */}
          showGrid
          onCropChange={setCrop}
          onZoomChange={setZoom}
          onRotationChange={setRotation}
          onCropComplete={onCropComplete}
        />
      </div>
      <div className="hr-cropper-controls">
        <label className="form-label" htmlFor="crop-zoom">Zoom</label>
        <input
          id="crop-zoom"
          type="range"
          className="hr-range"
          min={1}
          max={3}
          step={0.05}
          value={zoom}
          onChange={e => setZoom(Number(e.target.value))}
        />
        <div className="d-flex gap-2 mt-2 flex-wrap">
          <button
            type="button"
            className="btn btn-outline-secondary btn-sm"
            aria-label="Rotate left 90°"
            onClick={() => setRotation(r => (r + 270) % 360)}
          ><Icon name="rotateLeft" /> 90°</button>
          <button
            type="button"
            className="btn btn-outline-secondary btn-sm"
            aria-label="Rotate right 90°"
            onClick={() => setRotation(r => (r + 90) % 360)}
          ><Icon name="rotateRight" /> 90°</button>
          <button
            type="button"
            className="btn btn-outline-secondary btn-sm"
            onClick={() => { setCrop({ x: 0, y: 0 }); setZoom(1); setRotation(0); }}
          >Reset</button>
        </div>
      </div>
    </Modal>
  );
}

