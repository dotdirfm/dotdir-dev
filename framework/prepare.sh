set -eu
mkdir -p public/docs public/features
cp input/site/*.* public/
rm -f public/index.html
cp input/site/docs/revision.txt public/docs/
cp -R input/site/features/images public/features/
