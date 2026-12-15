# Export DISP Frame as a timeseries

This script takes an OPERA DISP-S1 frame and point-based WKT and prints it as json, performing rolling reference corrections.

## Setting up 
Note that to successfully run this script, the following requirements must be met:
- Must be run from an AWS EC2 environment in the `us-west-2` region
- A valid Earth Data Login Account (see https://urs.earthdata.nasa.gov/documentation for more information)

Then, create a [Conda](https://anaconda.org/anaconda/conda) environment using the included `environment.yaml` file.

`conda env create -f environment.yaml`

Activate the environment using

`conda env activate opera-disp`

Then, to run the script, provide a frame and point-based WKT string. For example, the command below would run the script for the frame 13199 at the location -135.7212, 57.0527: 

`python timeseries.py 13199 -p "POINT(-135.7212 57.0527)"`

## Outputs

An example output is: 

``` json
{
    "OPERA_L3_DISP-S1_IW_F13199_VV_20170502T025403Z_20170526T025404Z_v1.0_20250829T164443Z.nc": {
        "netcdf_uri": "s3:\/\/asf-cumulus-prod-opera-products\/OPERA_L3_DISP-S1_V1\/OPERA_L3_DISP-S1_IW_F13199_VV_20170502T025403Z_20170526T025404Z_v1.0_20250829T164443Z\/OPERA_L3_DISP-S1_IW_F13199_VV_20170502T025403Z_20170526T025404Z_v1.0_20250829T164443Z.nc",
        "bytes": 138412032.0,
        "reference_datetime": "2017-05-02T02:54:03.274",
        "secondary_datetime": "2017-05-26T02:54:04.285",
        "temporal_baseline": 24.0,
        "short_wavelength_displacement": 0.0115127563,
        "x": 456255.0,
        "y": 6323475.0,
        "frame": "F13199",
        "is_masked": false
    },
    "OPERA_L3_DISP-S1_IW_F13199_VV_20170502T025403Z_20170806T025408Z_v1.0_20250829T164443Z.nc": {
        "netcdf_uri": "s3:\/\/asf-cumulus-prod-opera-products\/OPERA_L3_DISP-S1_V1\/OPERA_L3_DISP-S1_IW_F13199_VV_20170502T025403Z_20170806T025408Z_v1.0_20250829T164443Z\/OPERA_L3_DISP-S1_IW_F13199_VV_20170502T025403Z_20170806T025408Z_v1.0_20250829T164443Z.nc",
        "bytes": 142606336.0,
        "reference_datetime": "2017-05-02T02:54:03.274",
        "secondary_datetime": "2017-08-06T02:54:08.680",
        "temporal_baseline": 96.0,
        "short_wavelength_displacement": 0.0220222473,
        "x": 456255.0,
        "y": 6323475.0,
        "frame": "F13199",
        "is_masked": false
    },
    ...
    "mean": {
        "netcdf_uri": null,
        "bytes": 135901357.0704225302,
        "reference_datetime": null,
        "secondary_datetime": null,
        "temporal_baseline": 1742.3098591549,
        "short_wavelength_displacement": 0.1073896587,
        "x": 456255.0,
        "y": 6323475.0,
        "frame": null,
        "is_masked": null
    }
```
