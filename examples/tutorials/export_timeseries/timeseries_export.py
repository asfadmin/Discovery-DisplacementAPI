import argparse
import re
import sys
from datetime import datetime, timedelta
from getpass import getpass

import asf_search as asf
import fsspec
import numpy as np
import pandas
import rasterio
import shapely
import xarray as xr
from pyproj import CRS, Transformer
from shapely import wkt as shapely_wkt
from shapely.geometry.base import BaseGeometry
from shapely.ops import transform

DATA_VARIABLES = [
    'netcdf_uri',
    'bytes',
    'reference_datetime',
    'secondary_datetime',
    'temporal_baseline',
    'short_wavelength_displacement',
]


class AuthenticationError(Exception):
    """For Errors authenticating with Earth Data Login Credentials"""


class TempCredentialsError(AuthenticationError):
    """Error class related to access temporary S3 credentials"""


class OutdatedStackException(Exception):
    """Raised when there is no valid data for the stack"""


class NaNAOIException(Exception):
    """All data found for AOI are NaN"""


def _latest_product_versions(values: xr.Dataset) -> xr.Dataset:
    """Remove duplicate products by their secondary datetime, keeping the latest version"""
    secondary = values['secondary_datetime'].to_series().sort_values()
    latest = secondary.drop_duplicates(keep='last').index.values
    return values.sel(source_file_name=latest)


def _minimum_version(values: xr.Dataset) -> xr.Dataset:
    """Only keep products of minimum version `0.9` or above"""
    mask = values.coords['source_file_name'].str.match(r'.*(v1\..).*\.nc?')
    return values.isel(source_file_name=mask)


def _calc_temporal_offsets(data: xr.Dataset):
    """Returns reference times and calculated temporal offset based off earliest reference_datetime value"""
    secondary_datetimes = data['secondary_datetime']
    reference_datetimes = data['reference_datetime']

    data['temporal_baseline'] = (
        (secondary_datetimes.dt.date - reference_datetimes.dt.date.min())
        .astype('timedelta64[s]')
        .dt.days
    )


def _wrap_wkt(wkt: str) -> tuple[BaseGeometry, BaseGeometry]:
    geometry = shapely_wkt.loads(wkt)
    wrapped = transform(_wrap_lon, geometry)
    return geometry, wrapped


def _wrap_lon(x, y, z=None):
    if abs(x) > 180:
        x = (x + 180) % 360 - 180

    return (x, y)


def _get_crs(data):
    spatial_ref = data.variables['spatial_ref']
    crs = rasterio.crs.CRS.from_string(spatial_ref.attrs['crs_wkt'])  # type: ignore
    return crs


# https://docs.xarray.dev/en/stable/generated/xarray.open_mfdataset.html#xarray.open_mfdataset
# pass to pre-process
def _read_layers_at_pixel(dataset: xr.Dataset, lat: float, lon: float) -> xr.Dataset:
    # reprojects lon lat to dataset projection, returns dict with reading at each layer
    crs = _get_crs(dataset)
    xx, yy = _to_crs(lat, lon, target_proj=crs.to_epsg())
    xx_index = np.abs(dataset.x.data - xx).argmin()
    yy_index = np.abs(dataset.y.data - yy).argmin()

    return dataset[DATA_VARIABLES].isel(x=xx_index, y=yy_index)


def _to_crs(lat: float, lon: float, source_proj='4326', target_proj='32610'):
    source_crs = CRS.from_epsg(source_proj)
    target_crs = CRS.from_epsg(target_proj)

    source_to_target = Transformer.from_crs(source_crs, target_crs)
    return source_to_target.transform(lat, lon)


def get_creds() -> dict:
    credentials_endpoint = 'https://cumulus.asf.earthdatacloud.nasa.gov/s3credentials'
    session = asf.ASFSession()
    edl_user = input('EDL Username')
    try:
        session.auth_with_creds(edl_user, getpass('EDL Password'))
    except asf.ASFAuthenticationError:
        raise AuthenticationError(
            f'Failed to authenticate EDL session {edl_user} with provided credentials.'
        )

    try:
        temp_credentials = session.get(credentials_endpoint).json()
    except:  # noqa: E722
        raise TempCredentialsError(
            f'Failed to acquire temporary S3 access credentials for provided EDL user {edl_user}'
        )
    return temp_credentials


def get_stack_for_frame(frame: int) -> xr.Dataset:
    temp_creds = get_creds()

    file_store = f's3://asf-cumulus-prod-opera-products/OPERA_L3_DISP-S1_STACK_V1/OPERA_L3_DISP-S1_IW_F{frame}_VV_V1/OPERA_L3_DISP-S1_IW_F{frame}_VV_short_wavelength_displacement.zarr.json.gz'
    fs = fsspec.filesystem(
        'reference',
        fo=file_store,
        remote_protocol='s3',
        target_options={
            'compression': 'gzip',
            'key': temp_creds['accessKeyId'],
            'secret': temp_creds['secretAccessKey'],
            'token': temp_creds['sessionToken'],
        },
        remote_options={
            'anon': False,
            'key': temp_creds['accessKeyId'],
            'secret': temp_creds['secretAccessKey'],
            'token': temp_creds['sessionToken'],
            'default_fill_cache': False,
            'skip_instance_cache': False,
            'default_cache_type': 'blockcache',
            'default_block_size': 64 * 1024 * 1024,
        },
    )
    m = fs.get_mapper('')
    zarr_store = xr.open_dataset(
        m,
        engine='zarr',
        backend_kwargs={'consolidated': False, 'group': '/', 'zarr_format': 2},
    )

    zarr_store = _latest_product_versions(zarr_store)
    zarr_store = _minimum_version(zarr_store)

    post_filter_count = len(zarr_store.source_file_name)

    if post_filter_count == 0:
        raise OutdatedStackException(
            f'No V1.0+ products found in stack "{file_store.split("/")[-1]}"',
        )

    _calc_temporal_offsets(zarr_store)
    return zarr_store


def _get_point_timeseries(zarr_store: xr.Dataset, point: shapely.Point) -> xr.Dataset:
    values = _read_layers_at_pixel(dataset=zarr_store, lon=point.x, lat=point.y)
    return values


def _within_one_day(date1: datetime, date2: datetime) -> bool:
    return abs(date1 - date2) <= timedelta(days=1)


def _fix_rolling_reference(
    data: pandas.DataFrame | pandas.Series,
) -> pandas.DataFrame | pandas.Series:
    # doing this in xarray was REALLY slow (possibly do to dask eval on each individual timestep, ~0.2-0.4s each)
    # performing fix with pandas dataframe significantly more performant

    # grab the first scene, use to offset first timestep to 0
    prev_granule = data.iloc[0]
    correction = 0

    for _, scene in data.iterrows():
        # apply last scene with previous reference date as offset
        if not _within_one_day(scene.reference_datetime, prev_granule.reference_datetime):
            correction += prev_granule.short_wavelength_displacement

        data.loc[scene.name, 'short_wavelength_displacement'] += correction
        prev_granule = scene

    # update reference dates
    for _, scene in data.iterrows():
        data.loc[scene.name, 'reference_datetime'] = data.iloc[0].reference_datetime

    return data


def _pandas_output(data: xr.Dataset, wkt: str):
    data = data.sortby('secondary_datetime')
    try:
        pandas_values = data.to_pandas()
    except Exception as e:
        print(e)
        raise
    nans = pandas_values['short_wavelength_displacement'].isna()

    if len(pandas_values[~nans]) == 0:
        raise NaNAOIException(f'No data exists for wkt "{wkt}"')

    pandas_values['short_wavelength_displacement'] = pandas_values[
        'short_wavelength_displacement'
    ].fillna(0)
    pandas_values = _fix_rolling_reference(pandas_values)

    pandas_values = pandas_values.reset_index().set_index('source_file_name')
    file_name = str(pandas_values.iloc[0].name)
    frame_name = re.search(r'.*_(F[1-9]*)_.*', file_name)
    if frame_name and len(frame_name.groups()):
        pandas_values['frame'] = np.full(len(pandas_values), frame_name.group(1))

    pandas_values.loc['mean'] = pandas_values[~nans].mean(skipna=True, numeric_only=True)
    pandas_values['is_masked'] = nans.astype(bool)
    out = pandas_values.to_json(date_format='iso', orient='index')
    return out


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='OPERA DISP Data Access script',
        description='A helper script for querying',
        # epilog='Text at the bottom of help',
    )
    parser.add_argument('frame', help='The frame to sample the point from (ex: 17229, 13199)')
    parser.add_argument(
        '-p',
        '--point',
        help='The POINT WKT string to query with (ex: POINT(-135.7212 57.0527))',
        required=True,
    )
    # parser.add_argument(
    #     '-m',
    #     '--maturity',
    #     help='The maturity to check with (ex: "test", "prod")',
    #     required=False,
    #     default='prod',
    # )

    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    frame = int(args.frame)
    aoi: str = args.point

    zarr_store = get_stack_for_frame(frame)

    geometry, wrapped_geometry = _wrap_wkt(aoi)
    assert isinstance(wrapped_geometry, shapely.Point)

    zarr_store = _get_point_timeseries(zarr_store, wrapped_geometry)

    output = _pandas_output(data=zarr_store, wkt=geometry.wkt)
    print(output)
    return 0


if __name__ == '__main__':
    sys.exit(main())
